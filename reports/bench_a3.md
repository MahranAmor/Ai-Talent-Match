# A3 learner benchmark (dev only: cross-validation on the 30 A3 training candidates)

Same protocol as A3 (5 folds by candidate, seeds 42-44, 14 features). The spent A3 test is not read.
Gain vs current: paired bootstrap over candidates (2,000 resamples) of the NDCG@10 difference.

| Learner | NDCG@10 | NDCG@5 | MRR | MAP | vs cosine | Δ vs current (95 % CI) |
|---|---|---|---|---|---|---|
| cosine (baseline) | 0.736 | 0.651 | 0.509 | 0.480 | — | — |
| LightGBM lambdarank (current, 7 leaves, 150 rounds) | 0.858 | 0.805 | 0.643 | 0.609 | +16.6% | — |
| LightGBM lambdarank (3 leaves, 150 rounds) | 0.862 | 0.805 | 0.663 | 0.620 | +17.1% | +0.004 (-0.019 to +0.028) |
| LightGBM lambdarank (15 leaves, 150 rounds) | 0.851 | 0.793 | 0.626 | 0.580 | +15.6% | -0.007 (-0.034 to +0.016) |
| LightGBM lambdarank (7 leaves, 75 rounds) | 0.863 | 0.807 | 0.641 | 0.608 | +17.2% | +0.005 (-0.008 to +0.019) |
| LightGBM lambdarank (7 leaves, 300 rounds) | 0.847 | 0.791 | 0.624 | 0.583 | +15.1% | -0.011 (-0.033 to +0.007) |
| LightGBM regression (pointwise) | 0.815 | 0.721 | 0.596 | 0.539 | +10.8% | -0.043 (-0.093 to +0.001) |
| HistGradientBoosting regression | 0.812 | 0.735 | 0.584 | 0.525 | +10.4% | -0.046 (-0.104 to +0.007) |
| Random forest regression | 0.856 | 0.785 | 0.644 | 0.596 | +16.3% | -0.002 (-0.035 to +0.030) |
| Ridge regression | 0.855 | 0.789 | 0.643 | 0.579 | +16.2% | -0.003 (-0.049 to +0.038) |
| Logistic regression (grade >= 2) | 0.811 | 0.736 | 0.574 | 0.543 | +10.2% | -0.047 (-0.102 to -0.000) |
| Pairwise logistic (linear RankNet) | 0.846 | 0.792 | 0.647 | 0.594 | +14.9% | -0.012 (-0.069 to +0.045) |
