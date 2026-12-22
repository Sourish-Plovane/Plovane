## Small files read whole: up to 80 lines

# Project benchmark: building and maintaining whole projects

18 generated projects, tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = price-weighted tokens saved by working with Plovane.

| | configs | helpers | writing code | build total | maintenance | everything |
|---|---|---|---|---|---|---|
| large (6, ~36491 lines) | 0.0% | -1.9% | 10.0% | 9.9% | 43.4% | 13.3% |
| medium (6, ~11173 lines) | 0.0% | -0.9% | 9.7% | 9.5% | 39.6% | 17.5% |
| small (6, ~5504 lines) | 0.0% | -1.4% | 9.6% | 9.1% | 38.0% | 21.7% |
| javascript (6, ~16137 lines) | 0.0% | -0.9% | 10.1% | 9.8% | 43.1% | 18.3% |
| python (6, ~17724 lines) | 0.0% | -2.4% | 9.3% | 9.0% | 34.6% | 15.8% |
| typescript (6, ~19308 lines) | 0.0% | -0.9% | 9.9% | 9.7% | 43.3% | 18.4% |
| **all** | **0.0%** | **-1.4%** | **9.8%** | **9.5%** | **40.4%** | **17.5%** |
| all, pooled tokens | 0.0% | -1.4% | 9.9% | 9.8% | 40.8% | 15.7% |

Helper searches: 8. Advice: use 0 (passed the helper's tests 0), check 0 (passed 0), write 8. Top result a strong fit 0 times, of which 0 passed; some top-3 result passes 0.
