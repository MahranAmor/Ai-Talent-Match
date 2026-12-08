# TalentMatch: test results, fix and recommendations

Adam, 2026-12-08. Full version: https://claude.ai/artifact/752im4NMBBDMfKSmB1hZbg

## Summary

The recruiter side works end to end. One bug was found and fixed on this branch: recruiter summaries could come out empty. Before any public demo, the app needs a login with roles and a small database, because today every profile, offer and ranking lives in memory and anyone who reaches the server can call every endpoint.

## Recruiter side test results

Tested on commit 9714483 (branch a1-profileur), RTX 4050, Ollama qwen2.5, 600 offers, 60 demo applicants.

| Feature | Endpoint | Result | Time |
| --- | --- | --- | --- |
| Draft offer, French brief (PFE Data Scientist, Sfax) | `/api/offers/draft` | OK, all 6 brief facts kept | 39 s |
| Draft offer, English brief | `/api/offers/draft` | OK | 31 s |
| Rewrite agentic wording | `/api/offers/rewrite` | OK, agentic terms 4 to 2 | 23 s |
| Rank 60 applicants, KPMG actuarial offer | `/api/rankings` | OK, top 5 all actuaries | 16 s |
| Rank 60 applicants, drafted offer | `/api/rankings` | OK, top 5 all data profiles | 40 s |
| Recruiter summary | `/api/summaries` | Bug: empty for QP034 (fixed below) | 31 to 38 s |
| Bias audit, N1 and G1, blind on and off | `/api/audit/counterfactual` | OK, delta 0 on the top applicant | 12 to 20 s |
| Bad inputs (unknown offer, empty title, short text, bad variant) | several | Rejected with 404 or 422 | instant |

## Fix: empty recruiter summaries

The A7 summary dropped every sentence the NLI check rejected, with no second chance. The A4 letter already rewrites a rejected sentence once from the evidence before removing it; A7 skipped that step.

For QP034 on the KPMG offer, Qwen wrote one long sentence packing three facts. NLI gave it 0.56, below the threshold, so the summary was empty on every run.

**Change** (`src/service/engine.py`): the rewrite-then-recheck loop from `application()` moved into one function, `verify_units()`, now called by both A4 and A7. A4 behaves exactly as before.

| Applicant | Before | After |
| --- | --- | --- |
| QP034 (KPMG actuarial offer) | Empty, p_entail 0.56 | One sentence kept, p_entail 0.86 |
| QP087 (drafted Data Scientist offer) | One sentence, supported | One sentence kept, p_entail 1.00 |

## Smaller issues, not fixed yet

> **Status 2026-12-08:** all five addressed on dev data, numbers in `docs/review-2026-12-08-followup.md`.

1. Summaries come out as 1 sentence; the prompt asks for 2 to 3.
   *Status: done. 2-3 sentences kept in 14 of 16 dev summaries (was 7).*
2. One summary says "le candidat", which the prompt forbids.
   *Status: done. Pronoun subjects removed by rule; 0 of 16 dev summaries (was 1).*
3. On the drafted offer, the agentic rewrite changed nothing (agentic score 0.33 before and after).
   *Status: done. Reproduced: « travailler de manière autonome » is both an agentic term and an ESCO skill, so every rewrite was refused. 3 of 4 flagged dev drafts now rewritten; this exact case is still refused by the meaning check, and the recruiter can keep it with « Accepter quand même ».*
4. The bias audit gives delta 0 on every variant for the top applicant; worth trying on mid-ranked applicants, where a gap would show.
   *Status: done. 10 dev CVs × 4 offers, ranks 1-59: names never move the score; leave lines still moved 2 CVs, fixed in A1 (10 of 10 now unaffected). The audit page runs the six variants on any applicant at once.*
5. Candidate side, from an earlier test on a real CV: the letter Summary section is empty (likely the same cause as the A7 bug), the letter is generic, and some ESCO job codes are wrong.
   *Status: done. Summary never empty (factual fallback); letters name the offer (2 → 6 sentences on 6 real dev letters); wrong codes were skills (LLMs, Transformers…), now left out of ESCO by a reviewed list.*

## Recommendation: login and roles

> **Status 2026-12-08:** done (candidate, recruiter, admin; scrypt; signed session cookie; ownership checks).

Today the API has no authentication: anyone on the network can upload CVs, read rankings or run the audit. Keep it small and stdlib first:

| Piece | Proposal |
| --- | --- |
| Roles | `candidate`, `recruiter`, `admin` |
| Passwords | Hashed with `hashlib.scrypt` (stdlib), never stored in clear |
| Sessions | HttpOnly signed cookie (Starlette `SessionMiddleware`) |
| Route guard | One FastAPI dependency, `require_role("recruiter")`, on each endpoint |
| Isolation | A candidate sees only their own profiles and applications; a recruiter only their own offers and the applicants to them |
| Later | Google sign-in only if the app is deployed for real users |

The two existing spaces (candidate, recruiter) already map onto these roles, so the front end mostly needs a login page and a logout button.

## Recommendation: database and data management

> **Status 2026-12-08:** done (SQLite, apply flow, consent, 180-day retention, « Mes données », blind mode).

`PROFILES`, `RANKINGS`, `CUSTOM_OFFERS` and the job queue are Python dicts in `api.py`: a restart loses everything, and the recruiter only sees the 60 demo applicants, never real ones. One SQLite file (stdlib `sqlite3`) is enough for a student project; move to Postgres only if it is deployed for many users.

| Table | Holds |
| --- | --- |
| users | id, email, role, password hash, created |
| cvs | owner, file path, upload date, consent date |
| profiles | cv id, `CandidateProfile` as JSON, pipeline version |
| offers | recruiter, text, brief, created (the 600-offer corpus stays in files) |
| applications | profile, offer, letter JSON, status, date |
| rankings | offer, cached ranking JSON, computed date |

This also gives the missing link: a candidate applies to an offer, and the recruiter ranks real applicants.

CVs are personal data (GDPR, Tunisian law 2004-63):

- Consent checkbox at upload, with the date stored
- A "delete my data" action that removes the file and every row
- Retention limit, for example 6 months, then automatic deletion
- No CV text in logs; CV files stored outside the web root
- Blind mode (A8 masking) offered as a recruiter toggle
- Frozen evaluation data stays in files, never in the live database

## Proposed next steps

1. Review the change on branch `adam`; merge if fine. *Status: merged.*
2. Same test campaign on the candidate side (profile, search, score, letter) with several real CVs. *Status: done on the 5 real dev CVs (`scripts/real_dev_check.py`).*
3. Prompt fixes for the small issues above. *Status: done.*
4. SQLite database and the apply flow (candidate to offer to recruiter). *Status: done.*
5. Login with roles on top of it. *Status: done.*
6. Optional: more offer sources (France Travail API, Apify LinkedIn jobs, company PFE books) in a live index, kept apart from the frozen evaluation corpus. *Status: done (`src/service/sources.py`, « Autres sources »); France Travail needs the project's API keys and was not called yet.*
