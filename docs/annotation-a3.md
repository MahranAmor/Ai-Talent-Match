# A3 grading guideline — fit of one candidate to one offer (0 to 3)

Written before any pair was read. Grades are written by Claude from the CV text and the offer text
(the user does not correct labels); this is disclosed in every A3 report.

Unlike A2 (graded by domain and level), A3 is graded **per person**: two candidates of the same
domain can get different grades for one offer because of their skills.

## What is read

- **Candidate**: the CV text of the synthetic profile (invented person), as A1 normalised it, not
  A1's extraction, so that A1's errors are not built into the answers.
- **Offer**: title, company, description. Location and contract are ignored: they are the
  candidate's filters, applied in A2.

## The grades

| Grade | Meaning | Test |
|---|---|---|
| 3 | Strong fit: a recruiter would shortlist this CV | Same job; level matches (or one step off with a clear reason); covers nearly all the essential requirements |
| 2 | Good fit: worth applying | Same or very close job; at most one essential requirement missing, or one level step off |
| 1 | Weak fit: a stretch | Adjacent job (shared core skills, different role), or same job with several essential requirements missing, or two level steps off |
| 0 | No fit | Different job, or a hard requirement clearly failed (a regulated title, a degree or language the offer demands and the CV lacks, 8+ years asked of a student) |

**Essential requirements** are what the offer marks as required ("requis", "maîtrise", "must have",
"indispensable", or the first items of the profile section). "Nice to have" / "un plus" items never
lower a grade below 2 by themselves.

**Level** steps: stage < junior (0-2 years) < mid (3-5) < senior (5+), as in docs/annotation-a2.md.
A student is graded against internship offers on skills and field of study only.

**Ties**: when hesitating between two grades, give the lower one.

## Pairs

40 synthetic profiles (stratified by domain, 3-4 per domain, seed 2026), 8 offers each from A2's
default pre-selection (BM25 + level rerank, the profile's filters): ranks 1-3, 3 drawn from ranks
4-20, 2 drawn from ranks 21-50. This gives a spread of grades, as a pre-selection would.
Pairs are grouped by candidate (the CV is read once), the 8 offers in a random order and without
their rank; offers are shown with their missions and profile sections (the requirements).

## Splits

By profile, so that no candidate is in two splits: 30 profiles for training and model choice
(grouped cross-validation), 10 profiles held out as the test set, scored once.

## Reuse of the A2 queries

The profiles are the same synthetic CVs as the A2 queries. The A2 test is spent for **retrieval**;
A3 is a different task with its own answers and splits, so reusing the CVs is not reusing answers.

## Test protocol (fixed on 2026-12-03, before the test split is opened)

- Opened **once** with `python scripts/a3_eval.py --open-test`; `data/offers/a3/TEST_OPENED.json`
  marks it spent. No feature, parameter or grade changes after that.
- Primary method: **LightGBM lambdarank, all features**, the parameters in `scripts/a3_eval.py`
  (unchanged since the cross-validation), 3 seed models (42, 43, 44) trained on the 30 training
  candidates, scores averaged.
- Baseline (spec 4.5): raw BGE-M3 dense cosine. Target: NDCG@10 at least +20 % over the baseline.
  BM25, the cross-encoder, the A2 rank and the two reduced feature sets are reported alongside
  but do not decide the target.
- Known limits stated in advance: the labels are Claude's, not a human's; the pairs come from a
  BM25-based pre-selection; the test has 10 candidates and only 3 pairs graded 3.
