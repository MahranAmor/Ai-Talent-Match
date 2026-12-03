# A2 relevance answers: guideline

Written before any search result was looked at. The answers are written by Claude, not by the
user, from each offer's title, company and text; the method that retrieves an offer is never shown.

## What is graded

Each of the 544 offers of the frozen corpus (`data/offers/corpus_2026-12-02.jsonl`, SHA-256 in its
manifest) is graded **once**, independently of any query:

1. **Domains**: for each of the 12 profile domains, 2 (the offer is a job of this domain), 1 (an
   adjacent job a candidate of this domain could apply to with their skills), or absent (0).
   Domains: `ai_ml` AI/ML engineering (LLM, MLOps, applied ML), `ds` data science, `dl` deep
   learning, `cv` computer vision, `de` data engineering, `swe` software engineering (back-end,
   distributed systems), `web` web/full-stack, `emb` embedded systems/IoT, `sec` cybersecurity,
   `tel` telecom (radio, 4G/5G, O-RAN), `net` networking and cloud infrastructure (incl. DevOps/SRE),
   `act` actuarial science and insurance analytics.
   Rules: the main tasks decide, not a keyword ("Python" in a QA job is not `ds`); a consulting or
   BI analyst job is `ds` 1 at most; a DevOps job is `net` 2 and `swe` 1; a "Data & AI" job that
   mixes ML and data pipelines is 2 in both; sales, HR, support, management without technical work
   are graded nowhere.
2. **Level**: `stage` (internship, PFE), `junior` (0-2 years asked, or "junior"), `mid` (3-5 years,
   "confirmé"), `senior` (5+ years, senior, lead, principal, architect, manager). When the offer
   asks nothing, `junior` if LinkedIn says Entry level or Associate, else `mid`.

## From offer answers to query answers

A reference query has a domain, a seniority and filters (country; internships for students, other
contracts for the others). For a query, an offer's grade is its domain grade, then:

- 0 if the offer is outside the query's filters (an offer the filters exclude cannot be relevant);
- by level: student wants `stage`; junior: `junior` full, `mid` minus 1, `senior` 0;
  mid: `mid` full, `junior` and `senior` minus 1; senior: `senior` full, `mid` minus 1, `junior` 0.

Recall@10 counts offers of grade ≥ 1; NDCG@10 uses the grades 0/1/2 as gains.

## Known limit

Answers are by domain and level, not by person: two profiles of one domain and level share their
answers, whatever their individual skills. The score therefore measures whether the right *kind* of
job comes first, which is A2's job (a pre-selection of 50); fine ranking by skills is A3's.

## Test protocol (fixed on 2026-12-03, before the test queries were opened)

- Primary system: `agent+lvl` = profile query + LLM rewrite/critique (qwen2.5 7B, Ollama), hybrid
  BGE-M3 retrieval of 150 offers, level rerank (`offres.level`, penalty 0.5), top 50 kept.
  Target: NDCG@10 at least +15 % over BM25 on the test queries.
- Also reported, unchanged: bm25, dense, hybrid, bm25+lvl, hybrid+lvl, agent. `bm25+lvl` shows how
  much of the gain comes from the level rerank alone.
- Settings chosen on dev only: candidate level thresholds (2.5 and 8 years), penalty 0.5, prompt
  fixes after the first agent run. The offer level rules were written from this guideline and not
  fitted; they agree with the offer grades on 82 % of the 600 offers (they share the guideline's
  rules, so part of the level gain measures that agreement).
- Dev (24 scored queries): bm25 0.422, hybrid 0.423, bm25+lvl 0.497, agent 0.421, agent+lvl 0.524
  NDCG@10.
- The test queries are scored once; nothing is tuned afterwards.
