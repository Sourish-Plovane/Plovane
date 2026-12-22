# Real-repo maintenance benchmark

6 real repositories (dev: debug, fs-extra, semver, click, jinja2, requests; held-out: graceful-fs, http-cache-semantics, http2-wrapper, flask, rich, urllib3), 30 tasks per repository per seed, seeds [1, 2], tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of ml/evaluation/project_bench/real_repos.py.

## Pooled (all tokens summed) by flag set

| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |
|---|---|---|---|---|---|---|---|
| `grep_t3_miss20` | dev | -37.3% | -19.6% | 18.9% | **-6.0%** | -3.9% | 0/360 |
| `grep_t3_miss20` | all | -37.3% | -19.6% | 18.9% | **-6.0%** | -3.9% | 0/360 |
| `grep_t3_symbol_miss20` | dev | 28.5% | 24.0% | 19.0% | **22.7%** | 22.6% | 0/360 |
| `grep_t3_symbol_miss20` | all | 28.5% | 24.0% | 19.0% | **22.7%** | 22.6% | 0/360 |
| `grep_t3_symbol_miss5` | dev | 37.4% | 32.7% | 24.7% | **30.1%** | 30.0% | 0/360 |
| `grep_t3_symbol_miss5` | all | 37.4% | 32.7% | 24.7% | **30.1%** | 30.0% | 0/360 |

## Per repository: `grep_t3_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -9.8% | -10.2% | 18.9% | **1.7%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 11.6% | 4.7% | 20.5% | **13.0%** | 60 | 24 | 0 |
| semver (javascript) | dev | -81.4% | -35.2% | 17.9% | **-26.0%** | 60 | 84 | 0 |
| click (python) | dev | -26.9% | -19.7% | 20.0% | **-2.1%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -77.5% | -36.1% | 19.0% | **-15.6%** | 60 | 33 | 0 |
| requests (python) | dev | 0.2% | -11.2% | 17.5% | **5.9%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 11.9% | 4.7% | 19.7% | **12.2%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 32.1% | 17.8% | 21.1% | **22.8%** | 60 | 24 | 0 |
| semver (javascript) | dev | 8.9% | 20.4% | 15.7% | **15.5%** | 60 | 84 | 0 |
| click (python) | dev | 38.1% | 42.8% | 20.6% | **31.3%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 45.1% | 25.0% | 19.5% | **26.4%** | 60 | 33 | 0 |
| requests (python) | dev | 40.7% | 33.0% | 18.2% | **27.4%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol_miss5`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 24.1% | 23.4% | 22.1% | **23.0%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 43.4% | 19.3% | 28.2% | **29.1%** | 60 | 24 | 0 |
| semver (javascript) | dev | 23.5% | 24.4% | 19.6% | **22.2%** | 60 | 84 | 0 |
| click (python) | dev | 44.1% | 47.5% | 28.1% | **37.6%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 49.3% | 39.4% | 28.0% | **35.4%** | 60 | 33 | 0 |
| requests (python) | dev | 44.2% | 43.3% | 22.1% | **32.9%** | 60 | 25 | 0 |
