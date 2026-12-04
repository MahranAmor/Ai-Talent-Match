# A7 — Screening: evaluation protocol (spec 1.1, 1.2)

Written on 2026-12-04, before any A7 output exists. Spec: "Candidatures reçues → Classement +
résumés", proof "corrélation avec classement humain". Spec 9 (cuts) describes the recruiter-side
screening as "une réutilisation annoncée du moteur de scoring": A7 reuses A3 unchanged.

## What A7 does

For one offer and the applications received for it:

1. **Ranking.** Every applicant's CV is read by A1 (profile), then scored against the offer with
   the A3 features and the A3 LightGBM models (3 seeds, trained on A3's 30 training candidates,
   **not retrained**: A3 is frozen since its test). Applicants are sorted by score.
2. **Explanation**, per applicant, without generation: required skills of the offer found in the
   profile, required skills missing, level gap (A3 features `skill_*`, `level_*`).
3. **Summary**, for the top 5 only: 2–3 sentences generated from the applicant's CV passages
   (A4 `rag_schema` pipeline, same model and prompt style) and checked by the A4 NLI verifier;
   unsupported sentences are dropped, as in A4.

A7 never rejects anyone: it orders the list for the recruiter (spec 1.3). Its ranking is the input
of A8 (bias audit).

## Applicants

- The 60 synthetic profiles of `data/offers/eval/queries.json` **not used in A3** (A3 graded 40
  profiles; its model never saw these 60). Invented persons, so the CVs can be read and quoted.
- 12 domains, 4–6 applicants each; levels student 18, junior 20, mid 15, senior 7; FR 32, EN 28.

## Offers and pools

- Offer domains come from `data/offers/eval/offer_labels.json` (A2, written by Claude from each offer
  before any search; independent of A3 and A7).
- **Test:** one offer per domain (12 offers), drawn with seed 2026 among the offers whose primary
  domain (label 2) is that domain, FR or EN, and not in A3's pairs.
  **Dev:** 4 other offers, from 4 domains, same rule.
- **Pool of 12 applicants per offer**, as if they had applied: every free profile of the offer's
  primary domain (4–6), then profiles of the offer's secondary domains (label 1), then random
  profiles of other domains, up to 12. Seed 2026. The pool never uses A3 or A7 scores.
- Ids are written to `splits/a7.json` before any grading.

## Gold ranking ("classement humain")

- Each (offer, applicant) pair is graded 0–3 with the **A3 guideline** (`docs/annotation-a3.md`),
  unchanged. Grades are written by **Claude** (disclosed in the report; the user does not grade),
  from the CV text (A1's normalised text, not A1's extraction) and the offer's missions and profile sections (up to 4 000 characters; A3 used 1 600, which cut the requirements of long offers).
- Grading is grouped **by applicant** (one CV read once, its 2–4 offers in random order), blind to
  any system score. The gold ranking of an offer is its 12 applicants sorted by grade (ties allowed).

## Metrics

Per offer, then averaged over offers (mean and min):

| Metric | Use |
|---|---|
| **Spearman ρ** between system score and gold grade (ties: average ranks) | **primary**, spec 1.1 |
| Kendall τ-b | reported |
| NDCG@5 (gain = grade) | reported: the recruiter reads the top of the list |
| Precision@3 of "shortlist" (grade ≥ 2) | reported |

Methods compared (all from A3, nothing tuned on test):

- **A7 = A3 LightGBM** (all features, 3 seeds averaged): the system.
- Baselines: BGE-M3 dense cosine (A3's baseline), BM25, bge-reranker-v2-m3 alone, skill coverage
  of required skills alone.

**Target (set now):** mean Spearman ρ ≥ 0.6 for A7 on the 12 test offers, and A7 ≥ the cosine
baseline. ρ = 0.6 is a "strong" agreement by the usual reading; no published value exists for this
data.

Summaries (top 5 × 12 test offers = 60): share of sentences kept by the NLI verifier, and the
unsupported rate among kept sentences, graded by Claude against the CV (A4 definitions), reported.

## Dev

The 4 dev offers are used to check the pipeline end to end (features, pool sizes, grade spread,
summary prompt). No A3 parameter is changed. If the dev check shows a pipeline bug, it is fixed on
dev and recorded here before the test.

## Known limits, stated in advance

- Gold labels are Claude's, not a recruiter's; "classement humain" is approximated.
- Applicants are synthetic CVs; 12 per offer is small, so ρ per offer is noisy (one swap moves it).
- Grades 0–3 give many ties; Spearman with ties is lower than with a full order.
- The A3 model was trained to rank offers for one candidate; here it ranks candidates for one offer.
  The features are the same pairwise quantities, so the scores are comparable across candidates,
  but the training objective was not this one.

## Dev check (2026-12-04, 4 dev offers, 48 pairs)

- Pipeline runs end to end. Dev ranking (for information, nothing tuned): A7 mean ρ 0.66, dense
  cosine 0.64, BM25 0.67, cross-encoder 0.63, required-skill coverage 0.69. Dev grades are thin
  (offers are mid/senior, pools mostly students and juniors; two offers have no grade above 1).
- Summary prompt (`prompts/a7/summary.txt`), set on dev: first version wrote « le candidat … il »;
  the rule now forbids any subject (name, pronoun, "the candidate"). It then copied the name from the
  CV's first block, so the **name line is removed from the evidence before generation** (blind
  screening, spec 7.4). Dev after the fix: 20 summaries, 31 sentences, 26 kept by the verifier (84 %),
  3 summaries empty (every sentence rejected), 2 still with a pronoun. Frozen here.
- Explanation lists: "offer skills found" = every offer skill the profile has; "required skills
  missing" = skills of the offer's profile section not in the profile (A3 `skill_gaps`).
- Test grades are written before any A7 score on the test offers exists.
- **Test grades written 2026-12-04** (`data/a7/grades_test.json`, 144 pairs) before any A7 feature,
  score or summary was computed on the test offers. 36 of the 60 CVs had been read for dev; they were
  graded against the test offers from the same reading. Every test offer has at least two different
  grades; grade 3 is rare (6 pairs), most pools are 0/1-heavy because the offers are mid/senior.
