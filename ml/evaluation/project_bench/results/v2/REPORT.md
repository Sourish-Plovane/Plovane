## Small files read whole: up to 80 lines

# Project benchmark: building and maintaining whole projects

18 generated projects, tokenizer Qwen2.5-Coder BPE, output priced 5.0x input. Saved = price-weighted tokens saved by working with Plovane.

| | configs | helpers | writing code | build total | maintenance | everything |
|---|---|---|---|---|---|---|
| large (6, ~4347 lines) | -26.9% | -1.7% | 0.0% | -0.3% | 0.0% | -0.3% |
| medium (6, ~1758 lines) | -27.5% | -0.9% | 0.0% | -0.7% | 0.0% | -0.6% |
| small (6, ~975 lines) | -27.4% | -1.6% | 0.0% | -1.3% | 0.0% | -0.8% |
| javascript (6, ~2184 lines) | -31.0% | -0.8% | 0.0% | -0.8% | 0.0% | -0.5% |
| python (6, ~2609 lines) | -26.2% | -2.5% | 0.0% | -0.9% | 0.0% | -0.6% |
| typescript (6, ~2288 lines) | -24.6% | -0.8% | 0.0% | -0.7% | 0.0% | -0.5% |
| **all** | **-27.3%** | **-1.4%** | **0.0%** | **-0.8%** | **0.0%** | **-0.6%** |

Helper searches: 8. Advice: use 0 (passed the helper's tests 0), check 0 (passed 0), write 8. Top result a strong fit 0 times, of which 0 passed; some top-3 result passes 0.
