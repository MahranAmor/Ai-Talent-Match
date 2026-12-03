# A2 dev: 28 queries, 24 with at least one relevant offer

| Method | Recall@10 | NDCG@10 | Recall@50 | vs BM25 (NDCG@10) | 95 % CI of the gain | p50 latency |
|---|---|---|---|---|---|---|
| bm25 | 0.335 | 0.422 | 0.740 | — | — | 0.01 s |
| dense | 0.345 | 0.438 | 0.670 | +3.8 % | -13.1 to +23.3 % | 0.56 s |
| hybrid | 0.340 | 0.423 | 0.692 | +0.2 % | -14.7 to +16.3 % | 0.72 s |
| bm25+lvl | 0.346 | 0.497 | 0.759 | +17.8 % | +5.8 to +33.1 % | 0.01 s |
| dense+lvl | 0.351 | 0.502 | 0.703 | +19.0 % | -0.4 to +41.0 % | 0.55 s |
| hybrid+lvl | 0.328 | 0.493 | 0.699 | +16.8 % | -2.1 to +37.9 % | 0.70 s |

Gain = mean NDCG@10 of the method / mean NDCG@10 of BM25 - 1. CI: paired bootstrap over queries (2,000 resamples, seed 2026). Latency includes the LLM calls for the agent variants.
