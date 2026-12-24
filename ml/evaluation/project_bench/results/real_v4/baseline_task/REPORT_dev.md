# Real-repo maintenance benchmark

6 real repositories (dev: debug, fs-extra, semver, click, jinja2, requests; held-out: graceful-fs, http-cache-semantics, http2-wrapper, flask, rich, urllib3), 30 tasks per repository per seed, seeds [1, 2], tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of ml/evaluation/project_bench/real_repos.py.

## Pooled (all tokens summed) by flag set

| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |
|---|---|---|---|---|---|---|---|
| `none` | dev | 74.9% | 73.9% | 68.4% | **72.4%** | 62.9% | 0/360 |
| `none` | all | 74.9% | 73.9% | 68.4% | **72.4%** | 62.9% | 0/360 |
| `grep_t3` | dev | -23.7% | -7.6% | 26.9% | **4.5%** | 6.9% | 0/360 |
| `grep_t3` | all | -23.7% | -7.6% | 26.9% | **4.5%** | 6.9% | 0/360 |
| `grep_t3_symbol` | dev | 42.1% | 36.1% | 27.0% | **33.3%** | 33.4% | 0/360 |
| `grep_t3_symbol` | all | 42.1% | 36.1% | 27.0% | **33.3%** | 33.4% | 0/360 |
| `grep_t3_miss20` | dev | -38.3% | -18.7% | 16.4% | **-7.1%** | -4.6% | 0/360 |
| `grep_t3_miss20` | all | -38.3% | -18.7% | 16.4% | **-7.1%** | -4.6% | 0/360 |
| `grep_t3_symbol_miss20` | dev | 27.5% | 24.9% | 16.5% | **21.6%** | 21.9% | 0/360 |
| `grep_t3_symbol_miss20` | all | 27.5% | 24.9% | 16.5% | **21.6%** | 21.9% | 0/360 |
| `grep_t3_symbol_miss5` | dev | 39.4% | 33.7% | 25.7% | **31.3%** | 31.5% | 0/360 |
| `grep_t3_symbol_miss5` | all | 39.4% | 33.7% | 25.7% | **31.3%** | 31.5% | 0/360 |

## Per repository: `none`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 52.0% | 51.7% | 27.8% | **43.8%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 38.8% | 26.7% | 31.7% | **31.8%** | 60 | 24 | 0 |
| semver (javascript) | dev | 79.7% | 70.7% | 81.0% | **77.2%** | 60 | 84 | 0 |
| click (python) | dev | 75.0% | 82.2% | 71.6% | **77.4%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 81.5% | 83.6% | 74.7% | **80.2%** | 60 | 33 | 0 |
| requests (python) | dev | 66.0% | 74.1% | 61.7% | **67.1%** | 60 | 25 | 0 |

## Per repository: `grep_t3`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 16.0% | 17.8% | 28.3% | **21.7%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 22.8% | 6.3% | 31.1% | **20.9%** | 60 | 24 | 0 |
| semver (javascript) | dev | -56.7% | -31.1% | 21.9% | **-16.6%** | 60 | 84 | 0 |
| click (python) | dev | -21.0% | -11.4% | 29.5% | **6.3%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -69.7% | -17.9% | 27.5% | **-4.8%** | 60 | 33 | 0 |
| requests (python) | dev | 3.6% | 2.7% | 24.9% | **14.1%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 37.7% | 32.8% | 29.1% | **32.2%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 43.4% | 19.3% | 31.8% | **30.7%** | 60 | 24 | 0 |
| semver (javascript) | dev | 33.6% | 24.4% | 19.6% | **24.9%** | 60 | 84 | 0 |
| click (python) | dev | 44.1% | 51.1% | 30.1% | **39.7%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 52.9% | 43.2% | 28.0% | **37.2%** | 60 | 33 | 0 |
| requests (python) | dev | 44.2% | 46.9% | 25.6% | **35.6%** | 60 | 25 | 0 |

## Per repository: `grep_t3_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 2.1% | -0.1% | 9.1% | **4.1%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 17.6% | 4.7% | 24.7% | **16.3%** | 60 | 24 | 0 |
| semver (javascript) | dev | -76.4% | -37.5% | 14.5% | **-26.9%** | 60 | 84 | 0 |
| click (python) | dev | -29.2% | -29.2% | 19.4% | **-6.0%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -86.0% | -27.8% | 13.8% | **-18.1%** | 60 | 33 | 0 |
| requests (python) | dev | -15.8% | -8.4% | 18.1% | **3.1%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 23.8% | 14.9% | 10.0% | **14.6%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 38.2% | 17.8% | 25.4% | **26.1%** | 60 | 24 | 0 |
| semver (javascript) | dev | 13.8% | 18.0% | 12.3% | **14.6%** | 60 | 84 | 0 |
| click (python) | dev | 35.8% | 33.4% | 20.0% | **27.4%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 36.7% | 33.3% | 14.3% | **23.9%** | 60 | 33 | 0 |
| requests (python) | dev | 24.8% | 35.8% | 18.8% | **24.6%** | 60 | 25 | 0 |

## Per repository: `grep_t3_symbol_miss5`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 37.7% | 31.7% | 27.2% | **31.0%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 38.2% | 19.3% | 31.8% | **29.3%** | 60 | 24 | 0 |
| semver (javascript) | dev | 28.4% | 24.4% | 19.6% | **23.5%** | 60 | 84 | 0 |
| click (python) | dev | 44.1% | 42.9% | 26.8% | **35.4%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 52.9% | 39.5% | 28.0% | **36.2%** | 60 | 33 | 0 |
| requests (python) | dev | 40.2% | 46.9% | 23.7% | **33.6%** | 60 | 25 | 0 |
