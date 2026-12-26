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
trained adapter without training; ``--out DIR`` writes somewhere else.

The loss is on the answer only (``--loss-on answer``, the default since
2026-12-25). Runs before that trained on the whole chat, the file tree and README
included (about nine tenths of every example); ``--loss-on all`` repeats them.

    python ml/training/train_whiteboard_lora.py --smoke --model Qwen/Qwen2.5-0.5B-Instruct --out /tmp/wb_smoke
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


# Input: messages (list[dict]), loss_on (str)
# Output: dict
# Processing: One training example: prompt/completion (loss on the answer only) for "answer", the whole chat for "all".
# Changed by: Claude Code
# Date: 2026-12-25
def as_example(messages: list[dict], loss_on: str) -> dict:
    if loss_on == "all":
        return {"messages": messages}
    return {"prompt": messages[:-1], "completion": messages[-1:]}


# Input: tokenizer (PreTrainedTokenizer), rows (list[dict]), max_length (int)
# Output: int
# Processing: How many rows' full chats are longer than max_length tokens (training would cut their answers short).
# Changed by: Claude Code
# Date: 2026-12-25
def count_too_long(tokenizer, rows: list[dict], max_length: int) -> int:
    return sum(1 for r in rows if len(tokenizer.apply_chat_template(r["messages"], tokenize=True)) > max_length)


# Input: rows (list[dict]), n (int)
# Output: list[dict]
# Processing: The n rows with the shortest chats, for CPU smoke runs.
# Changed by: Claude Code
# Date: 2026-12-25
def shortest(rows: list[dict], n: int) -> list[dict]:
    return sorted(rows, key=lambda r: sum(len(m["content"]) for m in r["messages"]))[:n]


# Input: argv (list[str] | None)
# Output: int
# Processing: Train LoRA adapters (loss on the answer by default, or load trained ones with --adapter), answer the held-out prompts the way the whiteboard will, score them, and save adapter, predictions and metrics under --out.
# Changed by: Claude Code
# Date: 2026-12-25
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
                        help="repetition penalties to score with, comma-separated; the first is what the whiteboard uses; "
                             "empty: train only, no held-out answers")
    parser.add_argument("--no-score", action="store_true", help="train only: no held-out answers (same as --penalties=)")
    parser.add_argument("--loss-on", choices=("answer", "all"), default="answer",
                        help="answer: loss on the assistant turn only (default); all: the whole chat, as runs before 2026-12-25")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--eval-loss", action="store_true",
                        help="held-out loss after every epoch (about 4 minutes each for a 14B model): shows overfitting")
    parser.add_argument("--limit-train", type=int, default=None, help="use only this many training rows")
    parser.add_argument("--out", default=str(OUT), help="where adapter, predictions and metrics go")
    parser.add_argument("--eval-batch", type=int, default=8, help="held-out prompts answered at once")
    parser.add_argument("--adapter", default=None,
                        help="score an already trained adapter (a directory) instead of training a new one")
    parser.add_argument("--smoke", action="store_true",
                        help="check the whole pipeline on a CPU in minutes: full precision, 6 short rows, 2 steps, 2 held-out prompts")
    args = parser.parse_args(argv)
    args.out = Path(args.out)

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, set_seed

    from ml.whiteboard_data.harvest import EXAMPLES

    train_rows = read_rows(ROOT / "ml" / "data" / "whiteboard_sft_train.jsonl")
    eval_rows = read_rows(ROOT / "ml" / "data" / "whiteboard_sft_eval.jsonl")
    charts = {(e["repo"], e["diagram"]): e["chart"] for e in read_rows(EXAMPLES)}
    args.out.mkdir(parents=True, exist_ok=True)
    set_seed(args.seed)

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    if args.limit_train:
        train_rows = train_rows[:args.limit_train]
    if args.smoke:
        train_rows, eval_rows = shortest(train_rows, 6), shortest(eval_rows, 2)
    too_long = count_too_long(tokenizer, train_rows, args.max_length)
    print(f"{too_long} of {len(train_rows)} training chats are longer than {args.max_length} tokens", flush=True)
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
        scored, train_loss, train_seconds = train(args, model, tokenizer, train_rows, started, eval_rows)
    scored.eval()
    tokenizer.padding_side = "left"  # batched generation: prompts end where the answers start
    first = set(json.loads((ROOT / "ml" / "whiteboard_data" / "eval_v1.json").read_text())["repositories"])
    keys = ("parts_recall", "parts_precision", "parts_f1", "arrow_recall", "bad_lines")
    by_penalty = {}
    penalties = [] if args.no_score else [float(p) for p in args.penalties.split(",") if p.strip()]
    for penalty in penalties:
        predictions = answer_all(scored, tokenizer, eval_rows, charts, penalty=penalty, args=args)
        v1 = [p for p in predictions if p["repo"] in first]  # the projects the DeepSeek baseline was scored on
        by_penalty[str(penalty)] = {
            "held_out": {k: round(sum(p[k] for p in predictions) / len(predictions), 3) for k in keys} if predictions else {},
            "held_out_v1": {**({k: round(sum(p[k] for p in v1) / len(v1), 3) for k in keys} if v1 else {}), "examples": len(v1)}}
        print(json.dumps({"repetition_penalty": penalty, **by_penalty[str(penalty)]}), flush=True)
    chosen = by_penalty[str(penalties[0])] if penalties else {"held_out": {}, "held_out_v1": {}}
    mean, mean_v1 = chosen["held_out"], chosen["held_out_v1"]
    metrics = {"model": args.model, "settings": {**vars(args), "out": str(args.out)}, "train_examples": len(train_rows),
               "eval_examples": len(eval_rows), "train_rows_over_max_length": too_long, "train_loss": train_loss,
               "eval_loss_by_epoch": getattr(scored, "eval_losses", None),
               "train_seconds": train_seconds, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
               "held_out": mean, "held_out_v1": mean_v1, "by_repetition_penalty": by_penalty,
               "baseline_v1": {"deepseek-chat": {"parts_f1": 0.382, "arrow_recall": 0.155}}}
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print(json.dumps(metrics))
    return 0


# Input: model (PreTrainedModel), tokenizer (PreTrainedTokenizer), eval_rows (list[dict]), charts (dict), penalty (float), args (argparse.Namespace)
# Output: list[dict]
# Processing: Answer every held-out prompt the way the whiteboard asks (greedy, this repetition penalty, repeated lines dropped), args.eval_batch at a time, score each against the authors' diagram, and write them to <args.out>/predictions-<penalty>.jsonl as they come.
# Changed by: Claude Code
# Date: 2026-12-25
def answer_all(model, tokenizer, eval_rows: list[dict], charts: dict, *, penalty: float, args: argparse.Namespace) -> list[dict]:
    import torch

    from ml.whiteboard_data.evaluate import score_sketch

    prompts = [tokenizer.apply_chat_template(r["messages"][:2], tokenize=False, add_generation_prompt=True) for r in eval_rows]
    order = sorted(range(len(eval_rows)), key=lambda i: len(prompts[i]))  # similar lengths together: less padding
    path = Path(getattr(args, "out", OUT)) / f"predictions-{penalty}.jsonl"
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
# Processing: Train LoRA adapters on the train split (loss on the answer unless --loss-on all), optionally with held-out loss each epoch, and save them to <args.out>/adapter; returns the trained model, its loss and seconds taken.
# Changed by: Claude Code
# Date: 2026-12-25
def train(args: argparse.Namespace, model, tokenizer, train_rows: list[dict], started: float, eval_rows: list[dict] | None = None):
    from datasets import Dataset
    from peft import LoraConfig
    from trl import SFTConfig, SFTTrainer

    loss_on = getattr(args, "loss_on", "answer")
    eval_data = None
    if getattr(args, "eval_loss", False) and eval_rows:
        eval_data = Dataset.from_list([as_example(r["messages"], loss_on) for r in eval_rows])
    out = Path(getattr(args, "out", OUT))
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=Dataset.from_list([as_example(r["messages"], loss_on) for r in train_rows]),
        eval_dataset=eval_data,
        peft_config=LoraConfig(r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05, task_type="CAUSAL_LM",
                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]),
        args=SFTConfig(output_dir=str(out / "checkpoints"), num_train_epochs=args.epochs, learning_rate=args.lr,
                       per_device_train_batch_size=args.batch, gradient_accumulation_steps=1 if args.smoke else args.accumulate,
                       max_length=args.max_length, bf16=not args.smoke, logging_steps=1 if args.smoke else 5,
                       save_strategy="no", report_to=[], gradient_checkpointing=not args.smoke,
                       lr_scheduler_type="cosine", warmup_ratio=0.05, max_steps=2 if args.smoke else -1,
                       use_cpu=args.smoke, seed=getattr(args, "seed", 42),
                       eval_strategy="epoch" if eval_data is not None else "no", per_device_eval_batch_size=1),
    )
    result = trainer.train()
    train_seconds = round(time.time() - started, 1)
    trainer.model.save_pretrained(out / "adapter")
    tokenizer.save_pretrained(out / "adapter")
    trainer.model.eval_losses = [round(h["eval_loss"], 4) for h in trainer.state.log_history if "eval_loss" in h]
    trainer.model.config.use_cache = True  # turned off for gradient checkpointing; generating without it is far slower
    return trainer.model, round(result.training_loss, 4), train_seconds


if __name__ == "__main__":
    raise SystemExit(main())
