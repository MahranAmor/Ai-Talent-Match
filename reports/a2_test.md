# A2 test: 72 queries, 63 with at least one relevant offer

| Method | Recall@10 | NDCG@10 | Recall@50 | vs BM25 (NDCG@10) | 95 % CI of the gain | p50 latency |
|---|---|---|---|---|---|---|
| bm25 | 0.312 | 0.386 | 0.665 | — | — | 0.01 s |
| dense | 0.319 | 0.331 | 0.639 | -14.2 % | -31.8 to +8.6 % | 0.61 s |
| hybrid | 0.302 | 0.306 | 0.675 | -20.7 % | -35.4 to -4.5 % | 0.66 s |
| bm25+lvl | 0.311 | 0.428 | 0.684 | +10.9 % | +3.8 to +20.3 % | 0.01 s |
| hybrid+lvl | 0.335 | 0.377 | 0.709 | -2.4 % | -19.4 to +17.6 % | 0.65 s |
| agent | 0.279 | 0.308 | 0.675 | -20.4 % | -34.7 to -3.1 % | 94.41 s |
| agent+lvl | 0.294 | 0.376 | 0.714 | -2.6 % | -19.4 to +18.1 % | 94.41 s |

Gain = mean NDCG@10 of the method / mean NDCG@10 of BM25 - 1. CI: paired bootstrap over queries (2,000 resamples, seed 2026). Latency includes the LLM calls for the agent variants.
