# Stage 4: cross-encoder reranking

BAAI/bge-reranker-v2-m3 rescores the 20 best dense concepts (exact matches are kept). Score = alpha * reranker +
(1 - alpha) * dense similarity. alpha and threshold chosen on the TechWolf calibration half; reported on the
TechWolf evaluation half (675 mentions, never used for a choice) and the CV set (119 skills, development data).

| Concept text | alpha | Threshold | TW eval acc@1 | TW eval acc@5 | TW eval NIL F1 | TW eval end-to-end | CV acc@1 | CV acc@5 | CV NIL F1 | CV end-to-end |
|---|---|---|---|---|---|---|---|---|---|---|
| none (dense only) | 0.0 | 0.87 | 0.512 | 0.794 | 0.625 | 0.521 | 0.788 | 0.909 | 0.911 | 0.849 |
| label | 1.0 | 0.93 | 0.492 | 0.798 | 0.616 | 0.507 | 0.758 | 0.818 | 0.880 | 0.824 |
| label | 0.7 | 0.91 | 0.515 | 0.800 | 0.617 | 0.520 | 0.758 | 0.818 | 0.894 | 0.849 |
| label | 0.5 | 0.9 | 0.524 | 0.805 | 0.642 | 0.542 | 0.758 | 0.848 | 0.913 | 0.874 |
| label | 0.3 | 0.88 | 0.533 | 0.819 | 0.650 | 0.547 | 0.758 | 0.848 | 0.919 | 0.874 |
| desc | 1.0 | 0.85 | 0.490 | 0.778 | 0.627 | 0.535 | 0.788 | 0.879 | 0.904 | 0.857 |
| desc | 0.7 | 0.85 | 0.517 | 0.787 | 0.625 | 0.539 | 0.788 | 0.879 | 0.914 | 0.874 |
| desc | 0.5 | 0.9 | 0.517 | 0.803 | 0.625 | 0.542 | 0.788 | 0.879 | 0.911 | 0.866 |
| desc | 0.3 | 0.86 | 0.526 | 0.805 | 0.631 | 0.548 | 0.788 | 0.879 | 0.927 | 0.891 |

Chosen on the calibration half: **label, alpha 0.3, threshold 0.88**. Saved to esco_link.json under
"reranker", **disabled by default**: about 11 pairs per second on this CPU (2-4 minutes per CV); turn it
on with `profile_cv.py --rerank` or `Profiler.load(..., rerank=True)`.
