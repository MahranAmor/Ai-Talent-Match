# Fresh sealed test, A2 (run once on 2026-12-05)

24 fresh profiles (P101–P124), 21 with at least one relevant offer. Choices frozen in reports/bench_choices.md before this run. Relevance from the existing offer labels (docs/annotation-a2.md).

| Configuration | Recall@10 | NDCG@10 | Recall@50 |
|---|---|---|---|
| current: bm25 +lvl | 0.316 | 0.451 | 0.715 |
| chosen: rrf bm25 + e5-esco +lvl | 0.384 | 0.501 | 0.818 |

Gain in NDCG@10: +11.0 % (95 % CI +3.2 to +23.5 %, paired bootstrap over queries). Decision rule from reports/bench_choices.md: the change holds: adopt it.
