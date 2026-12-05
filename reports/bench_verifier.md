# Verifier benchmark (dev only, A4 dev labels)

Units: 256 supported (S), 114 unsupported (U/C), from 44 dev applications. Labels are Claude's (docs/annotation-a4.md). The spent A4 test is not read.

AUC = probability that a supported unit scores above an unsupported one. Recall of U at 90 % / 80 % of S kept = share of unsupported units caught when the threshold keeps 90 % / 80 % of the supported ones (the threshold is set on these same units, so it is optimistic for every scorer alike).

| Verifier | AUC (95 % CI) | U caught, 90 % S kept | U caught, 80 % S kept |
|---|---|---|---|
| mean(nli+rule, llm_llama3.1_8b) | 0.835 (0.793–0.882) | 57% | 71% |
| nli+rule | 0.807 (0.760–0.855) | 46% | 59% |
| min(nli+rule, llm_llama3.1_8b) | 0.798 (0.746–0.850) | 54% | 67% |
| mean(nli+rule, llm_qwen2.5_latest) | 0.778 (0.721–0.829) | 50% | 62% |
| mean(nli+rule, llm_llama3.2_3b) | 0.760 (0.703–0.803) | 35% | 54% |
| min(nli+rule, llm_qwen2.5_latest) | 0.752 (0.694–0.806) | 46% | 64% |
| nli | 0.743 (0.690–0.796) | 20% | 45% |
| rerank | 0.731 (0.678–0.789) | 34% | 46% |
| min(nli+rule, llm_llama3.2_3b) | 0.706 (0.648–0.763) | 33% | 46% |
| cosine | 0.697 (0.637–0.751) | 32% | 51% |
| llm_llama3.1_8b | 0.691 (0.636–0.752) | 28% | 44% |
| llm_qwen2.5_latest | 0.604 (0.538–0.672) | 18% | 35% |
| llm_llama3.2_3b | 0.566 (0.507–0.622) | 8% | 18% |

## Is the best combination really better? (paired, same units)

| Combination | AUC | Δ vs nli+rule (95 % CI, bootstrap over units) |
|---|---|---|
| rank mean of nli+rule and llama3.1:8b judge | 0.835 | +0.027 (−0.012 to +0.069) |
| raw 0.3 × nli+rule + 0.7 × llama3.1:8b | 0.820 | +0.013 (−0.009 to +0.035) |
| raw 0.5 × nli+rule + 0.5 × llama3.1:8b | 0.815 | +0.008 (−0.010 to +0.026) |
| raw 0.5 × nli+rule + 0.5 × qwen2.5 | 0.783 | −0.025 (−0.056 to +0.003) |

With the rank mapping fitted on one half of the applications and scored on the other (200 splits), the gain
is +0.018 on average (2.5–97.5 %: −0.021 to +0.059), positive in 76 % of splits.

**Reading.** Alone, every local LLM judge is weaker than the NLI verifier (best: llama3.1:8b, AUC 0.69
vs 0.81). Combined with it, llama3.1:8b adds a little, but no interval excludes zero, and it costs one LLM
call per unit plus a GPU swap. The qualifier rule is worth more than any model swap (nli 0.743 → nli+rule 0.807).
**Decision: keep the frozen verifier (mDeBERTa NLI + rule).**
