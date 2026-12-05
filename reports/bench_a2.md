# A2 retrieval benchmark (dev only: 28 queries, 24 with a relevant offer)

Same answers and filters as A2 (docs/annotation-a2.md). Gain is against the current A2 default, BM25 + level rerank; CI: paired bootstrap over queries (2,000 resamples). The spent A2 test is not read.

| Method | Recall@10 | NDCG@10 | Recall@50 | Δ NDCG@10 vs bm25 +lvl | 95 % CI |
|---|---|---|---|---|---|
| dense e5-esco +lvl | 0.397 | 0.561 | 0.815 | +12.9 % | +2.5 to +25.1 % |
| rrf bm25 + bge-m3 +lvl | 0.391 | 0.556 | 0.766 | +11.9 % | +2.5 to +22.7 % |
| rrf bm25 + e5-esco +lvl | 0.409 | 0.552 | 0.820 | +11.0 % | +3.8 to +18.9 % |
| dense e5-esco | 0.402 | 0.504 | 0.834 | +1.4 % | -14.1 to +19.9 % |
| dense bge-m3 +lvl | 0.351 | 0.501 | 0.702 | +0.9 % | -12.6 to +15.7 % |
| rrf bm25 + e5-base +lvl | 0.381 | 0.499 | 0.774 | +0.5 % | -10.7 to +11.7 % |
| bm25 +lvl | 0.346 | 0.497 | 0.759 | — | — |
| rrf bm25 + e5-esco | 0.413 | 0.492 | 0.832 | -0.9 % | -11.6 to +11.1 % |
| rrf bm25 + bge-m3 | 0.366 | 0.459 | 0.763 | -7.6 % | -20.0 to +5.6 % |
| dense bge-m3 | 0.345 | 0.437 | 0.670 | -12.0 % | -26.5 to +4.5 % |
| dense e5-base +lvl | 0.320 | 0.437 | 0.746 | -12.1 % | -32.3 to +7.9 % |
| rrf bm25 + e5-base | 0.370 | 0.428 | 0.780 | -13.9 % | -27.1 to +2.1 % |
| bm25 | 0.335 | 0.422 | 0.740 | -15.1 % | -24.9 to -5.5 % |
| dense e5-base | 0.294 | 0.315 | 0.711 | -36.7 % | -54.7 to -14.8 % |
