# Model benchmark: frozen choices (2026-12-05, before the fresh test is opened)

All choices below were made on dev data only. The spent A1–A8 tests were not read. The fresh sealed test
(data/fresh, P101–P124, SHA-256 in data/fresh/MANIFEST.json) has not been read by any agent. It is
opened once, after this file is written, and scored once.

Decision rule, fixed before the results: a component changes only if its dev gain has a 95 % paired
bootstrap interval that excludes zero on the role's main metric. Otherwise the current component stays:
it is simpler and costs nothing more.

Only local models were compared; nothing was downloaded. Candidates: Ollama qwen2.5 7B (current),
llama3.1 8B, llama3.2 3B; BGE-M3 (current), multilingual-e5-base, the A1 e5_esco; mDeBERTa XNLI (current),
bge-reranker-v2-m3.

| Role | Compared | Main dev metric | Best alternative | Decision |
|---|---|---|---|---|
| A2 retrieval | BM25, dense BGE-M3 / e5-base / e5-esco, RRF of BM25 with each, all ± level rerank (14 runs) | NDCG@10, 24 dev queries | RRF BM25 + e5-esco + level: +11.0 % (CI +3.8 to +18.9 %) | **Change** to RRF BM25 + e5-esco + level rerank |
| A3 ranking | LightGBM lambdarank (4 settings), pointwise LightGBM, HistGB, random forest, ridge, logistic, pairwise logistic | NDCG@10, 5-fold grouped CV × 3 seeds | 7 leaves / 75 rounds: +0.005 (CI −0.008 to +0.019) | Keep LightGBM lambdarank |
| A4 verifier | NLI ± qualifier rule, BGE-M3 cosine, bge-reranker, 3 LLM judges, rank combinations | AUC, 370 labelled dev units | NLI + rule combined with llama3.1 judge: +0.027 AUC (CI −0.012 to +0.069) | Keep NLI + qualifier rule |
| A4 generator | qwen2.5, llama3.1 8B, llama3.2 3B, full system (RAG + schema + NLI fix) | Unsupported rate among kept units, 12 dev applications, graded blind by Claude | llama3.1: 10.9 % vs 9.0 % (Δ CI −6.8 to +11.0 pts); more supported sentences (+2.4 per application, CI +0.7 to +4.1) | Keep qwen2.5 |
| A6 rewrite | same 3 LLMs | Accepted share and agentic density after, 30 dev offers | Qwen accepts 56 % (density −56 %); llama3.1 24 % (−21 %); llama3.2 23 % (−25 %) | Keep qwen2.5 |
| A6 draft | same 3 LLMs | Brief facts in the draft, 30 dev briefs | Qwen 98 %; llama3.1 63 %; llama3.2 60.5 % | Keep qwen2.5 |

## Notes per role

**A2.** Three runs clear the rule: dense e5-esco + level (+12.9 %, CI +2.5 to +25.1 %), RRF BM25 + BGE-M3 +
level (+11.9 %, CI +2.5 to +22.7 %) and RRF BM25 + e5-esco + level (+11.0 %, CI +3.8 to +18.9 %). The RRF
with e5-esco is chosen over the slightly higher dense run because it has the highest lower bound and the
best Recall@10 (0.409) and Recall@50 (0.820): A3 re-ranks the A2 shortlist, so recall matters more than
the top-10 order. Fourteen runs were compared on 24 queries, so the winner's dev gain is likely
optimistic; the fresh test is what decides whether the change holds.
The level rerank matters more than the encoder: without it, every method loses ground.

**A3.** No learner beats the current one; the top six are within 0.01 NDCG of each other. Pointwise
learners are clearly worse (0.81–0.82 vs 0.858).

**A4 verifier.** Alone, local LLM judges are poor verifiers (AUC 0.57–0.69). The qualifier rule adds more
(+0.064 AUC) than any model change. Report: reports/bench_verifier.md.

**A4 generator.** Labels: Claude, blind to the model (units of the three models shuffled together per
application, docs/annotation-a4.md), not checked by a human. llama3.1 writes longer applications and
keeps more content after the verifier (7.5 vs 5.1 supported sentences per application), but its
unsupported rate is not lower, and the A4 target is truthfulness (≤ 2 %), not length. Its typical
errors are the ones the verifier is weakest on: offer requirements restated as the candidate's
experience. All three models stay far from the 2 % target on dev (9–11 %).
Labels: data/bench/a4_model_labels.json (gitignored, quotes CVs).

**A6.** Qwen is far ahead on every measure; the Llama models are often rejected for changing language
(llama3.2: 41 of 67 rejections) or keeping the agentic term (llama3.1: 60 of 73).

**Not benchmarked.** The A2 agent's LLM (the agent is not the default path); A7 and A8 reuse A3 and A4
and inherit their choices; A1 has no model choice left open here (its encoders were set in A1).

## Fresh test protocol (fixed before opening)

The only change to test is A2. On the 24 fresh profiles:

1. A1 profiles each fresh CV (English for odd ids, French for even ids, as in A2), with the frozen A1 model.
2. Queries and filters are built exactly as in scripts/a2_build_queries.py (profile country; internships
   for students, other contracts otherwise). Domain and seniority come from data/fresh/data/roster.json.
3. Relevance comes from the existing offer labels (docs/annotation-a2.md), as in scripts/a2_eval.py. No
   new labels are written, so no grader sees the results before scoring.
4. Both configurations run once: current (BM25 + level rerank) and chosen (RRF BM25 + e5-esco + level
   rerank). Report NDCG@10, Recall@10, Recall@50 and the paired bootstrap interval of the gain.
5. The result is reported whatever it is. If the gain's interval does not exclude zero, the change is
   not adopted in the application.

The other roles keep their current components, so the fresh test would score them identically under
both configurations; they are not re-scored here.
