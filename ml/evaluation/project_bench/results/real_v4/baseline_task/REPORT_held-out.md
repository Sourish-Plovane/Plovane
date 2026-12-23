# Real-repo maintenance benchmark

6 real repositories (dev: debug, fs-extra, semver, click, jinja2, requests; held-out: graceful-fs, http-cache-semantics, http2-wrapper, flask, rich, urllib3), 30 tasks per repository per seed, seeds [1, 2], tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of ml/evaluation/project_bench/real_repos.py.

## Pooled (all tokens summed) by flag set

| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |
|---|---|---|---|---|---|---|---|
| `none` | held-out | 75.4% | 73.4% | 66.8% | **72.1%** | 69.5% | 0/360 |
| `none` | all | 75.4% | 73.4% | 66.8% | **72.1%** | 69.5% | 0/360 |
| `grep_t3` | held-out | 1.0% | 18.2% | 30.8% | **18.7%** | 18.3% | 0/360 |
| `grep_t3` | all | 1.0% | 18.2% | 30.8% | **18.7%** | 18.3% | 0/360 |
| `grep_t3_symbol` | held-out | 51.0% | 46.2% | 30.7% | **41.5%** | 40.7% | 0/360 |
| `grep_t3_symbol` | all | 51.0% | 46.2% | 30.7% | **41.5%** | 40.7% | 0/360 |
| `grep_t3_miss20` | held-out | -17.5% | 8.0% | 22.6% | **7.2%** | 7.1% | 0/360 |
| `grep_t3_miss20` | all | -17.5% | 8.0% | 22.6% | **7.2%** | 7.1% | 0/360 |
| `grep_t3_symbol_miss20` | held-out | 32.4% | 36.1% | 22.5% | **30.0%** | 29.5% | 0/360 |
| `grep_t3_symbol_miss20` | all | 32.4% | 36.1% | 22.5% | **30.0%** | 29.5% | 0/360 |
| `grep_t3_symbol_miss5` | held-out | 48.1% | 44.0% | 29.5% | **39.5%** | 38.7% | 0/360 |
| `grep_t3_symbol_miss5` | all | 48.1% | 44.0% | 29.5% | **39.5%** | 38.7% | 0/360 |

## Per repository: `none`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| graceful-fs (javascript) | held-out | 62.2% | 53.7% | 52.3% | **54.8%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 81.7% | 72.9% | 76.8% | **77.3%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 61.5% | 61.7% | 59.6% | **61.0%** | 60 | 23 | 0 |
| flask (python) | held-out | 79.5% | 78.2% | 73.7% | **77.0%** | 60 | 49 | 0 |
| rich (python) | held-out | 77.5% | 80.4% | 63.9% | **76.0%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 73.5% | 72.3% | 61.8% | **70.6%** | 60 | 48 | 0 |

## Per repository: `grep_t3`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| graceful-fs (javascript) | held-out | 8.7% | 14.6% | 34.4% | **24.4%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 8.7% | 23.5% | 30.7% | **21.9%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 9.4% | 16.1% | 25.3% | **16.7%** | 60 | 23 | 0 |
| flask (python) | held-out | 16.7% | 24.4% | 36.8% | **28.1%** | 60 | 49 | 0 |
| rich (python) | held-out | -16.7% | 16.9% | 21.3% | **8.5%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -11.3% | 9.0% | 30.6% | **10.2%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| graceful-fs (javascript) | held-out | 54.3% | 45.4% | 32.2% | **39.6%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 54.5% | 50.7% | 31.4% | **45.2%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 36.4% | 39.7% | 25.7% | **34.0%** | 60 | 23 | 0 |
| flask (python) | held-out | 60.9% | 46.8% | 37.4% | **45.6%** | 60 | 49 | 0 |
| rich (python) | held-out | 58.7% | 56.9% | 21.9% | **46.1%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 40.3% | 30.0% | 31.3% | **33.5%** | 60 | 48 | 0 |

## Per repository: `grep_t3_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| graceful-fs (javascript) | held-out | -1.9% | 3.6% | 27.2% | **15.5%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | -5.7% | 12.9% | 19.9% | **10.1%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | -2.8% | 7.7% | 23.8% | **9.2%** | 60 | 23 | 0 |
| flask (python) | held-out | -2.2% | 14.0% | 22.3% | **14.4%** | 60 | 49 | 0 |
| rich (python) | held-out | -40.5% | 4.1% | 12.0% | **-6.3%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -38.7% | 3.3% | 30.6% | **-0.1%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| graceful-fs (javascript) | held-out | 43.7% | 34.4% | 24.9% | **30.7%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 40.1% | 40.1% | 20.7% | **33.5%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 24.2% | 31.3% | 24.2% | **26.5%** | 60 | 23 | 0 |
| flask (python) | held-out | 41.9% | 36.4% | 22.9% | **31.8%** | 60 | 49 | 0 |
| rich (python) | held-out | 34.9% | 44.2% | 12.5% | **31.3%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 12.9% | 24.3% | 31.3% | **23.2%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol_miss5`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| graceful-fs (javascript) | held-out | 54.3% | 42.4% | 30.8% | **37.9%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 50.9% | 48.1% | 28.4% | **42.2%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 30.6% | 39.7% | 25.7% | **32.0%** | 60 | 23 | 0 |
| flask (python) | held-out | 56.9% | 43.4% | 35.3% | **42.6%** | 60 | 49 | 0 |
| rich (python) | held-out | 58.7% | 53.9% | 21.9% | **45.0%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 36.5% | 30.0% | 31.3% | **32.4%** | 60 | 48 | 0 |
