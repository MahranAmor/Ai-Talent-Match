# Changes of 2026-12-08 (Adam): live offers, report test, small UI fixes

Built on top of `12e608d` (A6 inclusive endings). The frozen evaluation (600-offer corpus, test sets,
reports/a1 … a8) is untouched: every number in the reports stays valid.

## 1. Live job offers (no more frozen-only offers)

The 600 offers in `data/offers/corpus_2026-12-02.jsonl` are frozen for the evaluation, so they age and
cover mostly tech and finance. Candidates now also get fresh offers under **Offres pour moi → Autres sources**.

- **Source: freehire.me** (`src/service/sources.py`, `from_freehire`): a free public API, no key, that
  aggregates offers from ~50 hiring platforms (same API as the ai-job-search repo). Only the search words,
  country and age filter are sent; no CV data leaves the machine.
- **Filters:** posted in the last 30 days; closed offers skipped; only offers located in Tunisia or France,
  or remote (the API's country filter also returns offers from other countries, they are dropped);
  HTML stripped, contacts masked (`mask_contacts`); duplicates across sources removed (same normalised
  title, company, city); offers older than `store.LIVE_DAYS` (60) deleted.
- **`refresh`:** 18 searches (`REFRESH_QUERIES`): data scientist, data engineer, ML, software, développeur,
  devops, cybersecurity, BI, stage PFE, embedded, finance, comptable, marketing digital, RH, commercial,
  designer, chef de projet, support client. France Travail is added automatically when
  `FT_CLIENT_ID` / `FT_CLIENT_SECRET` are set. BGE-M3 vectors are computed at the end, so a candidate's
  search takes ~2 s.
- **First run: 692 offers**, 0 errors. On Kaggle CVs the frozen corpus could not serve, it now finds e.g.
  an Accountant job in Sfax (finance CV) and a Graphic Designer job in Tunis (designer CV).

Command line (from `src/`):

```
..\.venv\Scripts\python -m service.sources freehire "data scientist" [--countries tn,fr] [--days 30] [--n 50]
..\.venv\Scripts\python -m service.sources refresh [--no-encode]
```

`scripts/refresh_offers.bat` runs the refresh (for Windows Task Scheduler, command in the file).

## 2. In the app

- **Refresh box** in "Autres sources": last refresh date and offer count, **Actualiser maintenant**
  (a queued job, 2 to 6 min, at most once an hour except for admins) and **Actualiser chaque jour
  automatiquement** (the server checks every 30 min and refreshes when the last run is over 24 h old).
- API (`src/service/api.py`): `GET /api/live/refresh` (status), `POST /api/live/refresh` (run now, 202 job),
  `PUT /api/live/refresh {auto}` (daily on/off). The setting is stored in a new `settings` table
  (`store.setting` / `store.set_setting`), so it survives a restart.
- **To review:** any signed-in user can tick the daily checkbox. Fine for one local machine; before any
  deployment it should be admin-only (comment in the code).
- **Results kept per tab:** switching between Offres du corpus / TalentMatch / Autres sources no longer clears
  the results. They are kept per profile in the browser's `sessionStorage` (nothing on the server, gone when
  the browser closes). A search still running lands in the tab that started it.
- **Show password:** eye button on the password field (sign-in and sign-up).

## 3. Robustness test on 96 public CVs

`scripts/kaggle_robustness.py`: the frozen app run as is on the Kaggle *Resume Dataset* (LiveCareer,
English, 24 job families), 4 CVs per family, seed 2026. The dataset and the output
(`data/external/kaggle_robustness.json`) stay under `data/`, never committed.

| | Result |
|---|---|
| A1 | 96/96 processed, median 3.5 s (p95 24 s), median 34 skills; jobs found in 93/96, ISCO code on 289/294 jobs; latest-job ESCO code right in ~2 of 3 (one reviewer, an estimate) |
| A2 · A3 | relevant offers for families the corpus covers; none for the others (corpus limit, now covered by live offers) |
| A4 | 12/12 letters; 115 units: 66 rewritten after verification, 31 removed for lack of evidence |

## 4. Tests

180 passed (`pytest -q`), including 2 new offline tests for freehire (fake API response: keeps local and
remote offers, drops other countries and closed offers, strips HTML; cross-source duplicate key).
Front end: `npm run build` (tsc + vite) passes.

## 5. Next steps (also in the report, "Pistes pour la suite")

Ideas taken from the ai-job-search repo, reusing A1, A3 gaps and A4 verification:

1. **Skill-gap plan:** missing skills grouped over all matched offers ("Docker missing in 7 of your 10 best
   offers") with learning resources. Effort: low.
2. **Application tracking:** status per application (sent, interview, offer, rejected, no answer) and a small
   dashboard. Effort: low.
3. **New-offer alerts:** after each refresh, score new offers for each saved profile ("3 nouvelles offres
   pour vous"). Effort: medium.
4. **A5 interview preparation:** likely questions, STAR answers from the CV, questions to ask, checked
   against the sent application with the A4 verifier. Effort: medium.
5. **Company card and salary range.** Effort: high (needs web access and reliable Tunisian salary data).
