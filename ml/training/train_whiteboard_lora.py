"""Fine-tune a small open model to draw project architectures as Plovane /sketch lines (LoRA).

Runs on a rented GPU (``vast_run.py run --job whiteboard``) or any CUDA box:

    python ml/training/train_whiteboard_lora.py --model Qwen/Qwen2.5-Coder-1.5B-Instruct --epochs 3

Reads ``ml/data/whiteboard_sft_{train,eval}.jsonl`` (from ``ml.whiteboard_data.prepare``),
trains LoRA adapters on the train split, then answers every held-out prompt
and scores the answers against the authors' diagrams with the same scorer the
hosted models get (``evaluate.score_sketch``), so the numbers compare directly.

Writes to ``ml/artifacts/whiteboard_lora/``: ``adapter/`` (the LoRA weights),
``metrics.json`` (settings, train loss, held-out scores for each repetition
penalty tried) and ``predictions-<penalty>.jsonl``. ``--adapter DIR`` scores a
trained adapter without training.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "ml" / "artifacts" / "whiteboard_lora"


# Input: path (Path)
# Output: list[dict]
# Processing: The rows of a JSONL file.
# Changed by: Claude Code
# Date: 2026-11-26
def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# Input: argv (list[str] | None)
# Output: int
# Processing: Train LoRA adapters (or load trained ones with --adapter), generate answers for the held-out prompts the way the whiteboard will (greedy, repetition penalty, repeated lines dropped), score them overall and on the first eval set, and save adapter, predictions and metrics.
# Changed by: Claude Code
# Date: 2026-11-28
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="Qwen/Qwen2.5-Coder-1.5B-Instruct")
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--max-length", type=int, default=5120)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--accumulate", type=int, default=8)
    parser.add_argument("--four-bit", action="store_true", help="load the base model in 4-bit (for 7B on a 24 GB card)")
    parser.add_argument("--penalties", default="1.1,1.0",
                        help="repetition penalties to score with, comma-separated; the first is what the whiteboard uses")
    parser.add_argument("--eval-batch", type=int, default=8, help="held-out prompts answered at once")
    parser.add_argument("--adapter", default=None,
                        help="score an already trained adapter (a directory) instead of training a new one")
    parser.add_argument("--smoke", action="store_true",
                        help="check the whole pipeline on a CPU in minutes: full precision, 2 steps, 2 held-out prompts")
    args = parser.parse_args(argv)

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from ml.whiteboard_data.harvest import EXAMPLES

    train_rows = read_rows(ROOT / "ml" / "data" / "whiteboard_sft_train.jsonl")
    eval_rows = read_rows(ROOT / "ml" / "data" / "whiteboard_sft_eval.jsonl")
    charts = {(e["repo"], e["diagram"]): e["chart"] for e in read_rows(EXAMPLES)}
    OUT.mkdir(parents=True, exist_ok=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    if args.smoke:
        eval_rows = eval_rows[:2]
    load = {"dtype": torch.float32 if args.smoke else torch.bfloat16}
    if not args.smoke:
        load["device_map"] = "auto"
    if args.four_bit:
        from transformers import BitsAndBytesConfig

        load["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16,
                                                         bnb_4bit_quant_type="nf4")
    model = AutoModelForCausalLM.from_pretrained(args.model, **load)

    started = time.time()
    if args.adapter:
        from peft import PeftModel

        scored = PeftModel.from_pretrained(model, args.adapter)
        train_loss, train_seconds = None, 0.0
    else:
        scored, train_loss, train_seconds = train(args, model, tokenizer, train_rows, started)
    scored.eval()
    tokenizer.padding_side = "left"  # batched generation: prompts end where the answers start
    first = set(json.loads((ROOT / "ml" / "whiteboard_data" / "eval_v1.json").read_text())["repositories"])
    keys = ("parts_recall", "parts_precision", "parts_f1", "arrow_recall", "bad_lines")
    by_penalty = {}
    for penalty in [float(p) for p in args.penalties.split(",")]:
        predictions = answer_all(scored, tokenizer, eval_rows, charts, penalty=penalty, args=args)
        v1 = [p for p in predictions if p["repo"] in first]  # the projects the DeepSeek baseline was scored on
        by_penalty[str(penalty)] = {
            "held_out": {k: round(sum(p[k] for p in predictions) / len(predictions), 3) for k in keys} if predictions else {},
            "held_out_v1": {**({k: round(sum(p[k] for p in v1) / len(v1), 3) for k in keys} if v1 else {}), "examples": len(v1)}}
        print(json.dumps({"repetition_penalty": penalty, **by_penalty[str(penalty)]}), flush=True)
    main_penalty = args.penalties.split(",")[0]
    mean, mean_v1 = by_penalty[str(float(main_penalty))]["held_out"], by_penalty[str(float(main_penalty))]["held_out_v1"]
    metrics = {"model": args.model, "settings": vars(args), "train_examples": len(train_rows),
               "eval_examples": len(eval_rows), "train_loss": train_loss,
               "train_seconds": train_seconds, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
               "held_out": mean, "held_out_v1": mean_v1, "by_repetition_penalty": by_penalty,
               "baseline_v1": {"deepseek-chat": {"parts_f1": 0.382, "arrow_recall": 0.155}}}
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print(json.dumps(metrics))
    return 0


# Input: model (PreTrainedModel), tokenizer (PreTrainedTokenizer), eval_rows (list[dict]), charts (dict), penalty (float), args (argparse.Namespace)
# Output: list[dict]
# Processing: Answer every held-out prompt the way the whiteboard asks (greedy, this repetition penalty, repeated lines dropped), args.eval_batch at a time, score each against the authors' diagram, and write them to predictions-<penalty>.jsonl as they come.
# Changed by: Claude Code
# Date: 2026-11-29
def answer_all(model, tokenizer, eval_rows: list[dict], charts: dict, *, penalty: float, args: argparse.Namespace) -> list[dict]:
    import torch

    from ml.whiteboard_data.evaluate import score_sketch

    prompts = [tokenizer.apply_chat_template(r["messages"][:2], tokenize=False, add_generation_prompt=True) for r in eval_rows]
    order = sorted(range(len(eval_rows)), key=lambda i: len(prompts[i]))  # similar lengths together: less padding
    path = OUT / f"predictions-{penalty}.jsonl"
    path.write_text("")
    predictions = []
    for start in range(0, len(order), args.eval_batch):
        batch = order[start:start + args.eval_batch]
        inputs = tokenizer([prompts[i] for i in batch], return_tensors="pt", padding=True, truncation=True,
                           max_length=args.max_length).to(model.device)
        # Autocast: after 4-bit training some layers hand float32 to the bfloat16 output layer, which the
        # first 7B run crashed on ("expected scalar type BFloat16 but found Float").
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16, enabled=not args.smoke):
            output = model.generate(**inputs, max_new_tokens=40 if args.smoke else 700, do_sample=False,
                                    repetition_penalty=penalty, pad_token_id=tokenizer.pad_token_id)
        for row_index, sequence in zip(batch, output):
            row = eval_rows[row_index]
            answer = tokenizer.decode(sequence[inputs["input_ids"].shape[1]:], skip_special_tokens=True)
            answer = "\n".join(list(dict.fromkeys(l.strip() for l in answer.splitlines() if l.strip()))[:40])  # as board_ai.draw does
            predictions.append({"repo": row["repo"], "diagram": row["diagram"], "answer": answer,
                                **score_sketch(answer, charts[(row["repo"], row["diagram"])])})
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(predictions[-1]) + "\n")
        print(f"penalty {penalty}: {len(predictions)}/{len(eval_rows)} answered", flush=True)
    return predictions


# Input: args (argparse.Namespace), model (PreTrainedModel), tokenizer (PreTrainedTokenizer), train_rows (list[dict]), started (float)
# Output: tuple[PreTrainedModel, float, float]
# Processing: Train LoRA adapters on the train split and save them to OUT/adapter; returns the trained model, its loss and seconds taken.
# Changed by: Claude Code
# Date: 2026-11-28
def train(args: argparse.Namespace, model, tokenizer, train_rows: list[dict], started: float):
    from datasets import Dataset
    from peft import LoraConfig
    from trl import SFTConfig, SFTTrainer

    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=Dataset.from_list([{"messages": r["messages"]} for r in train_rows]),
        peft_config=LoraConfig(r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05, task_type="CAUSAL_LM",
                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]),
        args=SFTConfig(output_dir=str(OUT / "checkpoints"), num_train_epochs=args.epochs, learning_rate=args.lr,
                       per_device_train_batch_size=args.batch, gradient_accumulation_steps=args.accumulate,
                       max_length=args.max_length, bf16=not args.smoke, logging_steps=1 if args.smoke else 5,
                       save_strategy="no", report_to=[], gradient_checkpointing=not args.smoke,
                       lr_scheduler_type="cosine", warmup_ratio=0.05, max_steps=2 if args.smoke else -1,
                       use_cpu=args.smoke),
    )
    result = trainer.train()
    train_seconds = round(time.time() - started, 1)
    trainer.model.save_pretrained(OUT / "adapter")
    tokenizer.save_pretrained(OUT / "adapter")
    trainer.model.config.use_cache = True  # turned off for gradient checkpointing; generating without it is far slower
    return trainer.model, round(result.training_loss, 4), train_seconds


if __name__ == "__main__":
    raise SystemExit(main())
