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
authors'-diagram scorer and the checker. Writes to ``ml/artifacts/whiteboard_lora/`` (or ``--out``):
``adapter/``, ``samples.jsonl``, ``predictions-<penalty>.jsonl`` and ``metrics.json``.

Since 2026-12-25: ``--pairs-per-prompt`` takes more than one pair from a prompt's versions,
``--rpo-alpha`` adds the chosen answers' own loss (best-of-N fine-tuning folded into DPO),
``--best-file`` writes each prompt's best version as SFT rows for a rejection-sampling round.
Defaults repeat the old recipe.

    python ml/training/prefer_whiteboard.py --smoke --model Qwen/Qwen2.5-0.5B-Instruct --adapter /tmp/wb_smoke/adapter --out /tmp/wb_smoke_dpo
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

from train_whiteboard_lora import OUT, answer_all, read_rows, shortest  # noqa: E402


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


# Input: answer (str), chart (dict | None)
# Output: float | None
# Processing: How close an answer is to the authors' own diagram: the mean of parts F1 and arrow F1 (parts F1 alone when the diagram has no arrows); None without a diagram.
# Changed by: Claude Code
# Date: 2026-12-26
def gold_score(answer: str, chart: dict | None) -> float | None:
    if not chart:
        return None
    from ml.whiteboard_data.evaluate import score_sketch

    s = score_sketch(answer, chart)
    return (s["parts_f1"] + s["arrow_f1"]) / 2 if s["reference_arrows"] else s["parts_f1"]


# Input: rows (list[dict]), drawn (list[dict]), roots (dict[str, Path]), charts (dict | None), gold_weight (float)
# Output: list[dict]
# Processing: Score every drawn version: the code check (each project read once), mixed with closeness to the authors' diagram by gold_weight where one exists, since the check alone rates a star of top folders near the authors' drawing.
# Changed by: Claude Code
# Date: 2026-12-26
def check_all(rows: list[dict], drawn: list[dict], roots: dict[str, Path], charts: dict | None = None,
              gold_weight: float = 0.0) -> list[dict]:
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
            scores = [check(a, known)["score"] for a in item["answers"]]
            chart = (charts or {}).get((repo, row["diagram"])) if gold_weight else None
            if chart:
                scores = [round((1 - gold_weight) * c + gold_weight * gold_score(a, chart), 4)
                          for c, a in zip(scores, item["answers"])]
            checked.append({"repo": repo, "diagram": row["diagram"], "messages": row["messages"][:2],
                            "answers": item["answers"], "scores": scores})
    return checked


# Input: checked (list[dict]), min_gap (float), per_prompt (int)
# Output: list[dict]
# Processing: Up to per_prompt pairs per prompt, matched from the outside in (best with worst, second best with second worst, ...), each kept when the two differ by at least min_gap and are different, non-empty answers.
# Changed by: Claude Code
# Date: 2026-12-25
def make_pairs(checked: list[dict], min_gap: float, per_prompt: int = 1) -> list[dict]:
    pairs = []
    for item in checked:
        ranked = sorted(zip(item["scores"], item["answers"]), key=lambda pair: pair[0])
        for k in range(min(per_prompt, len(ranked) // 2)):
            (low, worst), (high, best) = ranked[k], ranked[-1 - k]
            if high - low >= min_gap and best.strip() and best != worst:
                pairs.append({"prompt": item["messages"], "chosen": [{"role": "assistant", "content": best}],
                              "rejected": [{"role": "assistant", "content": worst}], "gap": round(high - low, 3)})
    return pairs


# Input: checked (list[dict]), floor (float)
# Output: list[dict]
# Processing: Each prompt's best-checked version, when it scores at least floor, as a chat row (system, user, assistant) for rejection-sampling fine-tuning.
# Changed by: Claude Code
# Date: 2026-12-25
def best_rows(checked: list[dict], floor: float) -> list[dict]:
    rows = []
    for item in checked:
        score, answer = max(zip(item["scores"], item["answers"]), key=lambda pair: pair[0])
        if score >= floor and answer.strip():
            rows.append({"repo": item["repo"], "diagram": item["diagram"], "check": score,
                         "messages": item["messages"] + [{"role": "assistant", "content": answer}]})
    return rows


# Input: model (PeftModel), tokenizer, pairs (list[dict]), args (argparse.Namespace)
# Output: tuple[PeftModel, float]
# Processing: DPO on the pairs (plus the chosen answers' own loss when args.rpo_alpha is set), within args.train_minutes: the "default" adapter learns, the "reference" copy of the starting adapter holds it close; save the learned adapter to <args.out>/adapter and return the model and its loss.
# Changed by: Claude Code
# Date: 2026-12-25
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
        args=DPOConfig(output_dir=str(args.out / "checkpoints"), beta=args.beta, learning_rate=args.lr,
                       num_train_epochs=args.epochs, per_device_train_batch_size=1,
                       gradient_accumulation_steps=1 if args.smoke else args.accumulate, max_length=args.max_length,
                       max_prompt_length=args.max_length - 800, bf16=not args.smoke, gradient_checkpointing=not args.smoke,
                       logging_steps=1 if args.smoke else 5, save_strategy="no", report_to=[],
                       lr_scheduler_type="cosine", warmup_ratio=0.1, max_steps=2 if args.smoke else -1,
                       use_cpu=args.smoke, model_adapter_name="default", ref_adapter_name="reference",
                       rpo_alpha=args.rpo_alpha, seed=args.seed),
    )
    trainer.add_callback(Budget())
    result = trainer.train()
    trainer.model.save_pretrained(args.out / "adapter", selected_adapters=["default"])
    tokenizer.save_pretrained(args.out / "adapter")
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
# Processing: Clone, sample (or read versions vLLM drew), check, pair, train with DPO, then score the held-out answers both ways and save adapter, samples, best-of-N rows, predictions and metrics under --out.
# Changed by: Claude Code
# Date: 2026-12-26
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
    parser.add_argument("--gold-weight", type=float, default=0.0,
                        help="share of the pair score from closeness to the authors' diagram (0 = code check only)")
    parser.add_argument("--min-gap", type=float, default=0.08, help="smallest checker gap between best and worst to make a pair")
    parser.add_argument("--beta", type=float, default=0.1)
    parser.add_argument("--lr", type=float, default=5e-6)
    parser.add_argument("--epochs", type=float, default=1)
    parser.add_argument("--train-minutes", type=float, default=75, help="time budget for training")
    parser.add_argument("--accumulate", type=int, default=8)
    parser.add_argument("--max-length", type=int, default=5120)
    parser.add_argument("--eval-batch", type=int, default=8)
    parser.add_argument("--limit-train", type=int, default=None, help="use only this many training prompts")
    parser.add_argument("--pairs-per-prompt", type=int, default=1,
                        help="pairs taken from each prompt's versions, best with worst first (default 1, the old recipe)")
    parser.add_argument("--rpo-alpha", type=float, default=None,
                        help="weight of the chosen answers' own loss added to DPO (RPO); unset: plain DPO")
    parser.add_argument("--best-file", default=None, help="write each prompt's best version here as SFT rows (JSONL)")
    parser.add_argument("--best-floor", type=float, default=0.8, help="lowest check score a --best-file row may have")
    parser.add_argument("--penalty", type=float, default=1.1, help="repetition penalty for the held-out answers")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--start-metrics", default=None,
                        help="metrics.json of the fine-tuning that made --adapter, kept in this run's metrics as 'sft'")
    parser.add_argument("--out", default=str(OUT), help="where adapter, samples, predictions and metrics go")
    parser.add_argument("--smoke", action="store_true", help="check the pipeline on a CPU: tiny model, few prompts, 2 steps")
    args = parser.parse_args(argv)
    args.out = Path(args.out)

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, set_seed

    set_seed(args.seed)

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
        train_rows, eval_rows = shortest(train_rows, 3), shortest(eval_rows, 2)
    examples = read_rows(EXAMPLES)
    wanted = {r["repo"] for r in train_rows + eval_rows}
    roots = clone_all([e for e in examples if e["repo"] in wanted])
    charts = {(e["repo"], e["diagram"]): e["chart"] for e in examples}
    args.out.mkdir(parents=True, exist_ok=True)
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
    checked = check_all(rows, drawn, roots, charts, args.gold_weight)
    with (args.out / "samples.jsonl").open("w", encoding="utf-8") as handle:
        for item in checked:
            handle.write(json.dumps({k: item[k] for k in ("repo", "diagram", "answers", "scores")}) + "\n")
    best = best_rows(checked, args.best_floor)
    if args.best_file:
        Path(args.best_file).write_text("".join(json.dumps(r) + "\n" for r in best), encoding="utf-8")
    pairs = make_pairs(checked, args.min_gap, args.pairs_per_prompt)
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
    predictions = answer_all(model, tokenizer, eval_rows, charts, penalty=args.penalty, args=args)
    keys = ("parts_recall", "parts_precision", "parts_f1", "arrow_recall", "bad_lines")
    held_out = {k: round(sum(p[k] for p in predictions) / len(predictions), 3) for k in keys} if predictions else {}
    held_out_check = check_predictions(predictions, roots)
    lap("score")

    flat = [s for item in checked for s in item["scores"]]
    start = json.loads(Path(args.start_metrics).read_text()) if args.start_metrics and Path(args.start_metrics).is_file() else None
    metrics = {"model": args.model, "method": "dpo", "settings": {**vars(args), "out": str(args.out)},
               "train_prompts": len(checked), "best_rows": len(best),
               "projects_cloned": len(roots), "samples_checked": len(flat),
               "sample_check_mean": round(sum(flat) / len(flat), 3) if flat else None,
               "best_of_samples_mean": round(sum(max(i["scores"]) for i in checked) / len(checked), 3) if checked else None,
               "pairs": len(pairs), "pair_gap_mean": round(sum(p["gap"] for p in pairs) / len(pairs), 3),
               "train_loss": loss, "seconds": timings,
               "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
               "held_out": held_out, "held_out_check": held_out_check,
               **({"sft": {k: start.get(k) for k in ("settings", "train_loss", "train_seconds", "eval_loss_by_epoch",
                                                     "train_rows_over_max_length", "held_out", "held_out_v1")}} if start else {})}
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print(json.dumps(metrics), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
