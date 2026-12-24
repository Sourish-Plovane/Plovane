# Real-repo maintenance benchmark

12 real repositories (dev: debug, fs-extra, semver, click, jinja2, requests; held-out: graceful-fs, http-cache-semantics, http2-wrapper, flask, rich, urllib3), 30 tasks per repository per seed, seeds [1, 2], tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of ml/evaluation/project_bench/real_repos.py.

## Pooled (all tokens summed) by flag set

| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |
|---|---|---|---|---|---|---|---|
| `none` | dev | 74.7% | 71.5% | 68.3% | **71.4%** | 61.6% | 27/360 |
| `none` | held-out | 74.6% | 67.8% | 65.1% | **69.2%** | 66.2% | 110/360 |
| `none` | all | 74.7% | 69.7% | 66.9% | **70.4%** | 63.9% | 137/720 |
| `grep_t3` | dev | -23.6% | -21.5% | 25.5% | **-0.6%** | 1.7% | 27/360 |
| `grep_t3` | held-out | -0.9% | -6.1% | 22.6% | **5.8%** | 5.7% | 110/360 |
| `grep_t3` | all | -12.0% | -13.5% | 24.3% | **2.5%** | 3.7% | 137/720 |
| `grep_t3_symbol` | dev | 38.7% | 19.7% | 26.1% | **26.9%** | 27.2% | 27/360 |
| `grep_t3_symbol` | held-out | 35.5% | 13.4% | 23.1% | **22.7%** | 21.6% | 110/360 |
| `grep_t3_symbol` | all | 37.0% | 16.4% | 24.8% | **24.9%** | 24.4% | 137/720 |
| `grep_t3_miss20` | dev | -120.1% | -145.1% | -33.6% | **-88.9%** | -78.8% | 27/360 |
| `grep_t3_miss20` | held-out | -84.3% | -49.5% | -26.6% | **-50.1%** | -47.2% | 110/360 |
| `grep_t3_miss20` | all | -101.7% | -95.4% | -30.6% | **-70.2%** | -63.0% | 137/720 |
| `grep_t3_symbol_miss20` | dev | -57.8% | -104.0% | -33.0% | **-61.3%** | -53.3% | 27/360 |
| `grep_t3_symbol_miss20` | held-out | -47.9% | -30.0% | -26.2% | **-33.2%** | -31.2% | 110/360 |
| `grep_t3_symbol_miss20` | all | -52.7% | -65.5% | -30.1% | **-47.8%** | -42.2% | 137/720 |
| `grep_t3_symbol_miss5` | dev | 0.3% | -1.0% | 17.8% | **7.9%** | 9.1% | 27/360 |
| `grep_t3_symbol_miss5` | held-out | 2.2% | -0.0% | 14.3% | **5.8%** | 5.4% | 110/360 |
| `grep_t3_symbol_miss5` | all | 1.3% | -0.5% | 16.3% | **6.9%** | 7.3% | 137/720 |

## Per repository: `none`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 49.8% | 44.2% | 26.9% | **39.8%** | 60 | 20 | 11 |
| fs-extra (javascript) | dev | 35.7% | 28.2% | 31.7% | **31.5%** | 60 | 24 | 1 |
| semver (javascript) | dev | 79.9% | 68.5% | 80.8% | **76.6%** | 60 | 84 | 15 |
| click (python) | dev | 75.0% | 79.5% | 71.6% | **76.1%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 81.5% | 82.2% | 74.7% | **79.7%** | 60 | 33 | 0 |
| requests (python) | dev | 66.0% | 71.2% | 61.7% | **66.1%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 60.2% | 46.0% | 47.4% | **49.5%** | 60 | 34 | 22 |
| http-cache-semantics (javascript) | held-out | 79.7% | 65.3% | 74.4% | **73.4%** | 60 | 48 | 53 |
| http2-wrapper (javascript) | held-out | 59.4% | 52.4% | 56.8% | **56.3%** | 60 | 23 | 35 |
| flask (python) | held-out | 79.5% | 73.7% | 73.7% | **75.0%** | 60 | 49 | 0 |
| rich (python) | held-out | 77.5% | 74.9% | 63.9% | **73.6%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 73.5% | 69.6% | 61.8% | **69.5%** | 60 | 48 | 0 |

## Per repository: `grep_t3`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 12.2% | 2.8% | 26.1% | **14.0%** | 60 | 20 | 11 |
| fs-extra (javascript) | dev | 16.5% | 2.5% | 31.1% | **18.0%** | 60 | 24 | 1 |
| semver (javascript) | dev | -51.1% | -43.6% | 15.4% | **-23.1%** | 60 | 84 | 15 |
| click (python) | dev | -21.0% | -33.7% | 29.5% | **-1.1%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -69.7% | -30.3% | 27.5% | **-7.9%** | 60 | 33 | 0 |
| requests (python) | dev | 3.6% | -10.9% | 24.9% | **10.6%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 4.6% | -3.9% | 19.7% | **9.8%** | 60 | 34 | 22 |
| http-cache-semantics (javascript) | held-out | 3.2% | -6.8% | 9.3% | **0.9%** | 60 | 48 | 53 |
| http2-wrapper (javascript) | held-out | 7.1% | -6.7% | 9.1% | **2.8%** | 60 | 23 | 35 |
| flask (python) | held-out | 16.7% | 1.7% | 36.8% | **19.2%** | 60 | 49 | 0 |
| rich (python) | held-out | -16.7% | -15.9% | 21.3% | **-4.1%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -11.3% | -4.3% | 30.6% | **5.3%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 28.1% | 13.9% | 26.9% | **21.8%** | 60 | 20 | 11 |
| fs-extra (javascript) | dev | 41.2% | 15.5% | 31.8% | **28.8%** | 60 | 24 | 1 |
| semver (javascript) | dev | 25.6% | 4.0% | 15.8% | **14.4%** | 60 | 84 | 15 |
| click (python) | dev | 44.1% | 28.9% | 30.1% | **32.3%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 52.9% | 30.8% | 28.0% | **34.1%** | 60 | 33 | 0 |
| requests (python) | dev | 44.2% | 33.3% | 25.6% | **32.1%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 37.3% | 18.7% | 20.2% | **22.4%** | 60 | 34 | 22 |
| http-cache-semantics (javascript) | held-out | 5.5% | -5.5% | 9.4% | **2.2%** | 60 | 48 | 53 |
| http2-wrapper (javascript) | held-out | 14.5% | -3.7% | 9.2% | **6.6%** | 60 | 23 | 35 |
| flask (python) | held-out | 60.9% | 24.1% | 37.4% | **36.6%** | 60 | 49 | 0 |
| rich (python) | held-out | 58.7% | 24.1% | 21.9% | **33.4%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 40.3% | 16.6% | 31.3% | **28.6%** | 60 | 48 | 0 |

## Per repository: `grep_t3_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -42.4% | -33.7% | 1.2% | **-21.3%** | 60 | 20 | 11 |
| fs-extra (javascript) | dev | -2.7% | -5.2% | 13.3% | **3.1%** | 60 | 24 | 1 |
| semver (javascript) | dev | -252.0% | -162.0% | -92.3% | **-159.9%** | 60 | 84 | 15 |
| click (python) | dev | -88.4% | -201.8% | -30.6% | **-98.7%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -205.4% | -300.9% | -44.3% | **-143.1%** | 60 | 33 | 0 |
| requests (python) | dev | -16.9% | -151.8% | -19.9% | **-53.2%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | -1.0% | -51.7% | 5.1% | **-14.0%** | 60 | 34 | 22 |
| http-cache-semantics (javascript) | held-out | -28.8% | -6.8% | -22.1% | **-17.8%** | 60 | 48 | 53 |
| http2-wrapper (javascript) | held-out | -25.5% | -31.0% | 9.1% | **-17.6%** | 60 | 23 | 35 |
| flask (python) | held-out | -101.9% | -56.6% | -24.0% | **-51.6%** | 60 | 49 | 0 |
| rich (python) | held-out | -108.0% | -122.7% | -143.1% | **-125.0%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -214.7% | -8.3% | 30.6% | **-57.0%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -26.5% | -22.6% | 1.9% | **-13.4%** | 60 | 20 | 11 |
| fs-extra (javascript) | dev | 21.9% | 7.8% | 14.0% | **14.0%** | 60 | 24 | 1 |
| semver (javascript) | dev | -175.3% | -114.4% | -91.8% | **-122.4%** | 60 | 84 | 15 |
| click (python) | dev | -23.4% | -139.2% | -30.0% | **-65.2%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -82.8% | -239.8% | -43.8% | **-101.0%** | 60 | 33 | 0 |
| requests (python) | dev | 23.6% | -107.6% | -19.2% | **-31.7%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 31.7% | -29.2% | 5.6% | **-1.4%** | 60 | 34 | 22 |
| http-cache-semantics (javascript) | held-out | -26.5% | -5.5% | -22.0% | **-16.6%** | 60 | 48 | 53 |
| http2-wrapper (javascript) | held-out | -18.1% | -28.0% | 9.2% | **-13.8%** | 60 | 23 | 35 |
| flask (python) | held-out | -57.7% | -34.2% | -23.4% | **-34.1%** | 60 | 49 | 0 |
| rich (python) | held-out | -32.6% | -82.7% | -142.6% | **-87.4%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -163.2% | 12.7% | 31.3% | **-33.6%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol_miss5`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 14.2% | -4.4% | 8.4% | **4.3%** | 60 | 20 | 11 |
| fs-extra (javascript) | dev | 41.2% | 15.5% | 20.0% | **23.9%** | 60 | 24 | 1 |
| semver (javascript) | dev | -74.8% | 4.0% | 15.8% | **-12.9%** | 60 | 84 | 15 |
| click (python) | dev | 44.1% | 15.0% | 20.4% | **23.0%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -14.9% | -40.6% | 28.0% | **1.6%** | 60 | 33 | 0 |
| requests (python) | dev | 44.2% | -3.7% | 10.2% | **14.8%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 31.7% | 18.7% | 13.5% | **18.0%** | 60 | 34 | 22 |
| http-cache-semantics (javascript) | held-out | 5.5% | -5.5% | 9.4% | **2.2%** | 60 | 48 | 53 |
| http2-wrapper (javascript) | held-out | -18.1% | -3.7% | 9.2% | **-5.3%** | 60 | 23 | 35 |
| flask (python) | held-out | 11.8% | 19.1% | 28.6% | **21.7%** | 60 | 49 | 0 |
| rich (python) | held-out | 11.9% | -34.7% | -9.1% | **-12.9%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -21.1% | 12.7% | 31.3% | **8.8%** | 60 | 48 | 0 |
