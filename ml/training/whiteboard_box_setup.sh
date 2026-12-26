#!/usr/bin/env bash
# Set up a rented GPU box and fine-tune the whiteboard model (LoRA).
#
# Run by vast_run.py (run --job whiteboard) from the repository root on the box.
# Needs GH_TOKEN (read access to this repository and public GitHub) to rebuild
# the examples from the committed manifest. Results land in
# ml/artifacts/whiteboard_lora/ for vast_run.py to collect.
#
#   WB_MODEL     base model (default Qwen/Qwen2.5-Coder-1.5B-Instruct)
#   WB_EPOCHS    training epochs (default 3)
#   WB_FLAGS     extra flags for train_whiteboard_lora.py (e.g. --four-bit for a 7B model)
#   WB_MODE      "prefer": preference training (prefer_whiteboard.py) from the adapter at WB_ADAPTER_URL
#                "full": fine-tune (WB_FLAGS), then draw versions with vLLM and preference-train
#                (WB_PREFER_FLAGS) on the same box: one model download, one rental
#   WB_CLEAN     1 (default): code links + cleaner (one diagram per repository); 0: plain prepare as before
#   WB_PREFER_FLAGS  flags for prefer_whiteboard.py and sample_whiteboard_vllm.py (WB_MODE=full;
#                in WB_MODE=prefer, WB_FLAGS is used as before)

set -euo pipefail

echo "== box =="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader || {
  echo "no nvidia-smi: this is not a GPU box, stopping" >&2
  exit 2
}
python3 --version

echo
echo "== python packages =="
python3 -m pip install -q --upgrade pip
# Pinned: the training script is written and smoke-tested against exactly these.
python3 -m pip install -q "transformers==4.56.2" "peft==0.17.1" "trl==0.21.0" "accelerate==1.10.1" "datasets==4.0.0" bitsandbytes hf_transfer
python3 -m pip install -q -e . --no-deps

echo
echo "== data =="
export PYTHONPATH="$PWD"
date -u +"%H:%M:%S fetching examples"
# In parallel with progress lines: one repository at a time took a box in Korea over 75 billed minutes.
python3 -m ml.whiteboard_data.fetch_manifest --workers 16
date -u +"%H:%M:%S examples fetched"
if [ "${WB_CLEAN:-1}" = 1 ]; then
  # Code links from the committed precomputed file (no checkouts), then the cleaner: one diagram per repository,
  # leaks, duplicates and unusable diagrams dropped; its chat files replace the plain ones.
  python3 -m ml.whiteboard_data.prepare --code-edges --links ml/whiteboard_data/code_links.json \
    --clones /root/wb_clones --out /root/wb_prep
  python3 -m ml.whiteboard_data.clean --prompts /root/wb_prep --out /root/wb_clean
  cp /root/wb_clean/sft_train.jsonl ml/data/whiteboard_sft_train.jsonl
  cp /root/wb_clean/sft_eval.jsonl ml/data/whiteboard_sft_eval.jsonl
  wc -l ml/data/whiteboard_sft_train.jsonl ml/data/whiteboard_sft_eval.jsonl
  date -u +"%H:%M:%S data ready"
else
  python3 -m ml.whiteboard_data.prepare
fi

echo
echo "== train (or score a trained adapter) =="
# The base model first, retried: a 14B download (~30 GB) once died on a dropped connection and took the run
# with it. Each retry resumes the files already fetched.
# A slow host once took three hours without finishing it, so the download has a
# deadline: past 40 minutes the run stops (and the box is destroyed) instead.
export HF_HUB_DOWNLOAD_TIMEOUT=60 HF_HUB_ENABLE_HF_TRANSFER=1
download_deadline=$(( $(date +%s) + 2400 ))
downloaded=no
for attempt in 1 2 3 4 5 6; do
  left=$(( download_deadline - $(date +%s) ))
  [ "$left" -gt 0 ] || break
  if timeout "$left" python3 -c "import sys; from huggingface_hub import snapshot_download; snapshot_download(sys.argv[1])" \
      "${WB_MODEL:-Qwen/Qwen2.5-Coder-1.5B-Instruct}"; then
    downloaded=yes; break
  fi
  echo "model download attempt $attempt failed; retrying"
  sleep 20
done
if [ "$downloaded" != yes ]; then
  echo "base model not downloaded within 40 minutes: this host is too slow, stopping" >&2
  exit 3
fi

# WB_ADAPTER_URL: score an already trained (encrypted) adapter instead of training a new one.
ADAPTER_FLAG=""
if [ -n "${WB_ADAPTER_URL:-}" ]; then
  curl -sSL -o /root/adapter.tar.gz.enc "$WB_ADAPTER_URL"
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -pass env:WB_KEY \
    -in /root/adapter.tar.gz.enc -out /root/adapter.tar.gz
  tar xzf /root/adapter.tar.gz -C /root && rm -f /root/adapter.tar.gz /root/adapter.tar.gz.enc
  ADAPTER_FLAG="--adapter /root/adapter"
fi
MODEL="${WB_MODEL:-Qwen/Qwen2.5-Coder-1.5B-Instruct}"
ART=ml/artifacts/whiteboard_lora

# Draw versions with vLLM from the adapter in $1, then preference-train from it with the flags in $2
# (the sampler reads the same flags, so both see the same prompts, samples and temperature).
prefer_from() {
  local start="$1" flags="$2" extra="${3:-}"
  # Versions are drawn with vLLM, in its own environment (its libraries clash with the training ones):
  # plain transformers took three hours for 472 prompts. If vLLM fails the run stops. transformers is pinned: vLLM 0.10.1 breaks on newer releases
  # ("Qwen2Tokenizer has no attribute all_special_tokens_extended").
  # vLLM's Triton kernels compile a small C helper at start-up; the image has no compiler
  # ("Failed to find C compiler").
  command -v gcc >/dev/null || { apt-get update -qq && apt-get install -y -qq gcc >/dev/null; }
  export CC=gcc
  SAMPLES=$ART/samples_raw.jsonl
  # shellcheck disable=SC2086
  if { [ -x /root/vllm-env/bin/python ] || { python3 -m venv /root/vllm-env \
         && /root/vllm-env/bin/pip install -q "vllm==0.10.1.1" "transformers==4.56.2"; }; } \
      && /root/vllm-env/bin/python ml/training/sample_whiteboard_vllm.py \
           --model "$MODEL" --adapter "$start" $flags --out "$SAMPLES"; then
    echo "vLLM drew the versions"
  else
    # The transformers fallback draws too few versions within any affordable time cap; stop now, cheaply.
    echo "vLLM sampling failed; stopping (see the error above)" >&2
    exit 4
  fi
  # shellcheck disable=SC2086
  python3 ml/training/prefer_whiteboard.py --model "$MODEL" $flags --adapter "$start" --samples-file "$SAMPLES" $extra
}

if [ "${WB_MODE:-}" = prefer ]; then
  [ -n "$ADAPTER_FLAG" ] || { echo "preference training needs the adapter to start from (WB_ADAPTER_URL)" >&2; exit 2; }
  prefer_from /root/adapter "${WB_FLAGS:-}"
elif [ "${WB_MODE:-}" = full ]; then
  # Fine-tune first (held-out answers only if WB_FLAGS asks for them: the preference step scores the final adapter).
  python3 ml/training/train_whiteboard_lora.py --model "$MODEL" --epochs "${WB_EPOCHS:-2}" ${WB_FLAGS:-}
  rm -rf /root/adapter_sft && cp -r "$ART/adapter" /root/adapter_sft && cp "$ART/metrics.json" /root/metrics_sft.json
  prefer_from /root/adapter_sft "${WB_PREFER_FLAGS:-}" "--start-metrics /root/metrics_sft.json"
  # The fine-tuned starting adapter travels inside the released one (vast_run.py uploads adapter/ only).
  cp -r /root/adapter_sft "$ART/adapter/sft_start"
else
  python3 ml/training/train_whiteboard_lora.py \
    --model "$MODEL" \
    --epochs "${WB_EPOCHS:-3}" ${WB_FLAGS:-} $ADAPTER_FLAG
fi

echo
echo "== done =="
cat "$ART/metrics.json"
