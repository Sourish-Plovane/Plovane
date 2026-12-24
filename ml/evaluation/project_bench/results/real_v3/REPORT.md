# Real-repo maintenance benchmark

12 real repositories (dev: debug, fs-extra, semver, click, jinja2, requests; held-out: graceful-fs, http-cache-semantics, http2-wrapper, flask, rich, urllib3), 30 tasks per repository per seed, seeds [1, 2], tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = 1 - plovane/scratch: **negative means Plovane cost more.** Rules: module docstring of ml/evaluation/project_bench/real_repos.py.

## Pooled (all tokens summed) by flag set

| flags | group | edit | add-param | add-function | all | all (mean of repos) | unlocated |
|---|---|---|---|---|---|---|---|
| `none` | dev | 74.9% | 73.9% | 68.4% | **72.4%** | 62.9% | 0/360 |
| `none` | held-out | 75.4% | 73.4% | 66.8% | **72.1%** | 69.5% | 0/360 |
| `none` | all | 75.1% | 73.7% | 67.7% | **72.3%** | 66.2% | 0/720 |
| `grep_t3` | dev | -23.7% | -7.6% | 26.9% | **4.5%** | 6.9% | 0/360 |
| `grep_t3` | held-out | 1.0% | 18.2% | 30.8% | **18.7%** | 18.3% | 0/360 |
| `grep_t3` | all | -11.0% | 5.8% | 28.6% | **11.4%** | 12.6% | 0/720 |
| `grep_t3_symbol` | dev | 42.1% | 36.1% | 27.0% | **33.3%** | 33.4% | 0/360 |
| `grep_t3_symbol` | held-out | 51.0% | 46.2% | 30.7% | **41.5%** | 40.7% | 0/360 |
| `grep_t3_symbol` | all | 46.6% | 41.3% | 28.6% | **37.2%** | 37.0% | 0/720 |
| `grep_t3_miss20` | dev | -140.8% | -113.6% | -25.1% | **-79.2%** | -70.5% | 0/360 |
| `grep_t3_miss20` | held-out | -128.9% | -33.7% | -40.3% | **-60.3%** | -59.3% | 0/360 |
| `grep_t3_miss20` | all | -134.7% | -72.0% | -31.8% | **-70.0%** | -64.9% | 0/720 |
| `grep_t3_symbol_miss20` | dev | -75.0% | -70.0% | -25.0% | **-50.5%** | -44.0% | 0/360 |
| `grep_t3_symbol_miss20` | held-out | -78.9% | -5.6% | -40.4% | **-37.5%** | -37.0% | 0/360 |
| `grep_t3_symbol_miss20` | all | -77.0% | -36.5% | -31.8% | **-44.2%** | -40.5% | 0/720 |
| `grep_t3_symbol_miss5` | dev | -1.3% | 16.6% | 19.6% | **13.9%** | 15.1% | 0/360 |
| `grep_t3_symbol_miss5` | held-out | 10.9% | 27.7% | 20.6% | **20.7%** | 18.8% | 0/360 |
| `grep_t3_symbol_miss5` | all | 5.0% | 22.3% | 20.0% | **17.2%** | 17.0% | 0/720 |

## Per repository: `none`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 52.0% | 51.7% | 27.8% | **43.8%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 38.8% | 26.7% | 31.7% | **31.8%** | 60 | 24 | 0 |
| semver (javascript) | dev | 79.7% | 70.7% | 81.0% | **77.2%** | 60 | 84 | 0 |
| click (python) | dev | 75.0% | 82.2% | 71.6% | **77.4%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 81.5% | 83.6% | 74.7% | **80.2%** | 60 | 33 | 0 |
| requests (python) | dev | 66.0% | 74.1% | 61.7% | **67.1%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 62.2% | 53.7% | 52.3% | **54.8%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 81.7% | 72.9% | 76.8% | **77.3%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 61.5% | 61.7% | 59.6% | **61.0%** | 60 | 23 | 0 |
| flask (python) | held-out | 79.5% | 78.2% | 73.7% | **77.0%** | 60 | 49 | 0 |
| rich (python) | held-out | 77.5% | 80.4% | 63.9% | **76.0%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 73.5% | 72.3% | 61.8% | **70.6%** | 60 | 48 | 0 |

## Per repository: `grep_t3`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 16.0% | 17.8% | 28.3% | **21.7%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 22.8% | 6.3% | 31.1% | **20.9%** | 60 | 24 | 0 |
| semver (javascript) | dev | -56.7% | -31.1% | 21.9% | **-16.6%** | 60 | 84 | 0 |
| click (python) | dev | -21.0% | -11.4% | 29.5% | **6.3%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -69.7% | -17.9% | 27.5% | **-4.8%** | 60 | 33 | 0 |
| requests (python) | dev | 3.6% | 2.7% | 24.9% | **14.1%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 8.7% | 14.6% | 34.4% | **24.4%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 8.7% | 23.5% | 30.7% | **21.9%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 9.4% | 16.1% | 25.3% | **16.7%** | 60 | 23 | 0 |
| flask (python) | held-out | 16.7% | 24.4% | 36.8% | **28.1%** | 60 | 49 | 0 |
| rich (python) | held-out | -16.7% | 16.9% | 21.3% | **8.5%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -11.3% | 9.0% | 30.6% | **10.2%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | 37.7% | 32.8% | 29.1% | **32.2%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 43.4% | 19.3% | 31.8% | **30.7%** | 60 | 24 | 0 |
| semver (javascript) | dev | 33.6% | 24.4% | 19.6% | **24.9%** | 60 | 84 | 0 |
| click (python) | dev | 44.1% | 51.1% | 30.1% | **39.7%** | 60 | 42 | 0 |
| jinja2 (python) | dev | 52.9% | 43.2% | 28.0% | **37.2%** | 60 | 33 | 0 |
| requests (python) | dev | 44.2% | 46.9% | 25.6% | **35.6%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 54.3% | 45.4% | 32.2% | **39.6%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 54.5% | 50.7% | 31.4% | **45.2%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | 36.4% | 39.7% | 25.7% | **34.0%** | 60 | 23 | 0 |
| flask (python) | held-out | 60.9% | 46.8% | 37.4% | **45.6%** | 60 | 49 | 0 |
| rich (python) | held-out | 58.7% | 56.9% | 21.9% | **46.1%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | 40.3% | 30.0% | 31.3% | **33.5%** | 60 | 48 | 0 |

## Per repository: `grep_t3_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -80.2% | -17.7% | 10.0% | **-18.1%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 3.6% | -1.4% | 5.7% | **2.8%** | 60 | 24 | 0 |
| semver (javascript) | dev | -320.2% | -73.8% | -43.9% | **-126.7%** | 60 | 84 | 0 |
| click (python) | dev | -88.4% | -179.5% | -30.6% | **-91.2%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -205.4% | -288.5% | -44.3% | **-140.0%** | 60 | 33 | 0 |
| requests (python) | dev | -16.9% | -138.2% | -19.9% | **-49.7%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | -66.2% | -24.4% | -10.3% | **-23.1%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | -151.3% | 0.5% | -73.9% | **-66.7%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | -102.1% | -56.7% | -15.3% | **-59.1%** | 60 | 23 | 0 |
| flask (python) | held-out | -101.9% | -33.8% | -24.0% | **-42.6%** | 60 | 49 | 0 |
| rich (python) | held-out | -108.0% | -89.9% | -143.1% | **-112.3%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -214.7% | 5.0% | 30.6% | **-52.1%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol_miss20`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -58.5% | -2.7% | 10.8% | **-7.6%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 24.2% | 11.6% | 6.4% | **12.6%** | 60 | 24 | 0 |
| semver (javascript) | dev | -229.9% | -18.3% | -46.2% | **-85.2%** | 60 | 84 | 0 |
| click (python) | dev | -23.4% | -117.0% | -30.0% | **-57.8%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -82.8% | -227.4% | -43.8% | **-98.0%** | 60 | 33 | 0 |
| requests (python) | dev | 23.6% | -94.0% | -19.2% | **-28.2%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | -20.6% | 6.4% | -12.5% | **-7.9%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | -105.6% | 27.7% | -73.1% | **-43.3%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | -75.0% | -33.1% | -14.9% | **-41.8%** | 60 | 23 | 0 |
| flask (python) | held-out | -57.7% | -11.5% | -23.4% | **-25.2%** | 60 | 49 | 0 |
| rich (python) | held-out | -32.6% | -49.9% | -142.6% | **-74.8%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -163.2% | 26.0% | 31.3% | **-28.8%** | 60 | 48 | 0 |

## Per repository: `grep_t3_symbol_miss5`

| repo | split | edit | add-param | add-function | all | tasks | call sites | unlocated |
|---|---|---|---|---|---|---|---|---|
| debug (javascript) | dev | -2.0% | 21.0% | 17.3% | **15.2%** | 60 | 20 | 0 |
| fs-extra (javascript) | dev | 43.4% | 19.3% | 20.0% | **25.8%** | 60 | 24 | 0 |
| semver (javascript) | dev | -75.1% | 24.4% | 19.6% | **-3.7%** | 60 | 84 | 0 |
| click (python) | dev | 44.1% | 37.2% | 20.4% | **30.5%** | 60 | 42 | 0 |
| jinja2 (python) | dev | -14.9% | -28.2% | 28.0% | **4.7%** | 60 | 33 | 0 |
| requests (python) | dev | 44.2% | 9.9% | 10.2% | **18.3%** | 60 | 25 | 0 |
| graceful-fs (javascript) | held-out | 27.9% | 45.4% | 24.8% | **31.6%** | 60 | 34 | 0 |
| http-cache-semantics (javascript) | held-out | 54.5% | 50.7% | 31.4% | **45.2%** | 60 | 48 | 0 |
| http2-wrapper (javascript) | held-out | -24.2% | -8.8% | 9.9% | **-8.2%** | 60 | 23 | 0 |
| flask (python) | held-out | 11.8% | 41.9% | 28.6% | **30.6%** | 60 | 49 | 0 |
| rich (python) | held-out | 11.9% | -1.9% | -9.1% | **-0.2%** | 60 | 52 | 0 |
| urllib3 (python) | held-out | -21.1% | 26.0% | 31.3% | **13.7%** | 60 | 48 | 0 |
