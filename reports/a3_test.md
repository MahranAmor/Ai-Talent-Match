# A3 fit scoring

## Cross-validation on the training candidates (30, 5 folds by candidate)

| Method | NDCG@10 | NDCG@5 | MRR | MAP | vs cosine (NDCG@10) |
|---|---|---|---|---|---|
| cosine (baseline) | 0.736 | 0.651 | 0.509 | 0.480 | +0.0 % |
| BM25 | 0.848 | 0.794 | 0.641 | 0.621 | +15.1 % |
| cross-encoder | 0.776 | 0.690 | 0.514 | 0.460 | +5.4 % |
| A2 rank | 0.843 | 0.775 | 0.632 | 0.601 | +14.6 % |
| LightGBM (all) | 0.858 ± 0.002 | 0.805 | 0.643 | 0.609 | +16.6 % |
| LightGBM (no_rerank) | 0.841 ± 0.001 | 0.784 | 0.596 | 0.572 | +14.2 % |
| LightGBM (semantic_only) | 0.813 ± 0.007 | 0.745 | 0.589 | 0.545 | +10.5 % |

LightGBM: mean ± standard deviation over seeds [42, 43, 44]. MRR and MAP count grades 2-3 as relevant.

## Feature importance (LightGBM, all features, gain share)

| Feature | Share |
|---|---|
| bm25 | 29.4 % |
| cos_dense | 12.6 % |
| n_skill_match | 11.1 % |
| sparse | 9.8 % |
| rerank | 7.5 % |
| skill_cov_demo | 6.6 % |
| cos_title | 6.5 % |
| skill_cov | 5.5 % |
| n_skill_missing_req | 5.5 % |
| skill_cov_req | 3.8 % |
| years_gap | 1.6 % |
| level_abs | 0.1 % |
| level_gap | 0.1 % |
| student_vs_job | 0.0 % |

## Test (9 candidates with a relevant offer, scored once)

| Method | NDCG@10 | NDCG@5 | MRR | MAP | distinct top-1 | vs cosine (NDCG@10) |
|---|---|---|---|---|---|---|
| cosine (baseline) | 0.822 | 0.758 | 0.611 | 0.488 | 0.89 | +0.0 % |
| BM25 | 0.797 | 0.701 | 0.472 | 0.442 | 1.00 | -3.0 % |
| cross-encoder | 0.833 | 0.766 | 0.500 | 0.436 | 1.00 | +1.4 % |
| A2 rank | 0.776 | 0.665 | 0.454 | 0.450 | 1.00 | -5.6 % |
| LightGBM (all) | 0.844 | 0.714 | 0.611 | 0.529 | 1.00 | +2.7 % |
| LightGBM (no_rerank) | 0.823 | 0.708 | 0.509 | 0.501 | 1.00 | +0.1 % |
| LightGBM (semantic_only) | 0.791 | 0.710 | 0.519 | 0.418 | 1.00 | -3.8 % |

LightGBM on test: the 3 seed models trained on all training candidates, scores averaged.
