# Real-repo maintenance benchmark

6 real repositories (dev: debug, fs-extra, semver, click, jinja2, requests; held-out: graceful-fs, http-cache-semantics, http2-wrapper, flask, rich, urllib3), 30 tasks per repository per seed, seeds [1, 2], tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of ml/evaluation/project_bench/real_repos.py.

## Pooled (all tokens summed) by flag set

| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |
|---|---|---|---|---|---|---|---|
| `grep_t3_miss20` | dev | -165.5% | -93.9% | -59.7% | **-94.4%** | -82.9% | 0/360 |
| `grep_t3_miss20` | all | -165.5% | -93.9% | -59.7% | **-94.4%** | -82.9% | 0/360 |
| `grep_t3_symbol_miss20` | dev | -99.7% | -50.3% | -59.6% | **-65.7%** | -56.4% | 0/360 |
| `grep_t3_symbol_miss20` | all | -99.7% | -50.3% | -59.6% | **-65.7%** | -56.4% | 0/360 |
| `grep_t3_symbol_miss5` | dev | 20.3% | 16.5% | 10.2% | **14.5%** | 16.1% | 0/360 |
| `grep_t3_symbol_miss5` | all | 20.3% | 16.5% | 10.2% | **14.5%** | 16.1% | 0/360 |

## Per repository: `grep_t3_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -37.4% | -19.6% | -4.2% | **-16.7%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 12.9% | -1.4% | 15.9% | **9.5%** | 60 | 24 | 0 |
| semver (javascript) | dev | -312.0% | -113.3% | -109.7% | **-164.2%** | 60 | 84 | 0 |
| click (python) | dev | -70.1% | -191.4% | -70.2% | **-110.6%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -303.3% | -122.1% | -121.3% | **-160.8%** | 60 | 33 | 0 |
| requests (python) | dev | -131.2% | -72.6% | -8.3% | **-54.4%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -15.7% | -4.6% | -3.4% | **-6.2%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 33.5% | 11.6% | 16.6% | **19.3%** | 60 | 24 | 0 |
| semver (javascript) | dev | -221.7% | -57.8% | -111.9% | **-122.7%** | 60 | 84 | 0 |
| click (python) | dev | -5.0% | -128.9% | -69.6% | **-77.2%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -180.6% | -61.0% | -120.8% | **-118.8%** | 60 | 33 | 0 |
| requests (python) | dev | -90.6% | -28.5% | -7.6% | **-32.9%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol_miss5`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 37.7% | 25.9% | 22.2% | **26.6%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 33.5% | 19.3% | 31.8% | **28.1%** | 60 | 24 | 0 |
| semver (javascript) | dev | -20.7% | 24.4% | 19.6% | **10.6%** | 60 | 84 | 0 |
| click (python) | dev | 44.1% | 8.1% | -37.2% | **-6.7%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 52.9% | -28.2% | 28.0% | **19.4%** | 60 | 33 | 0 |
| requests (python) | dev | 4.6% | 46.9% | 10.2% | **18.3%** | 60 | 25 | 0 |
