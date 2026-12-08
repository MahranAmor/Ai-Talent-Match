# Follow-up to Adam's review (docs/review-2026-12-08-adam.md)

2026-12-08. Every number below is measured on **development data**: the A1–A8 test sets and the fresh
test P101–P124 are spent and were not opened, and the real test2 CVs (R19–R20) stay sealed. Answers
for the dev checks (ESCO links, occupations) were decided by Claude, as before.

| Point | Cause found | Change | Dev result |
|---|---|---|---|
| 1. Summaries of 1 sentence | Schema allowed 1 | `minItems 2, maxItems 3`; rewrite once before removal | 2–3 sentences kept: 7 → 14 of 16 pairs |
| 2. "le candidat" | Prompt rule ignored, rewrites in 1st person | Pronoun subject removed by rule before the NLI check | 1 → 0 of 16 |
| 3. Agentic rewrite changed nothing | Reproduced (score 0.33 before and after). « travailler de manière autonome » is both an agentic term and an ESCO skill, so every rewrite was refused as "skill lost"; the model also swapped in same-register synonyms; the lexicon's hint for « compétitif » was itself agentic; « gratification / rémunération compétitive » was flagged (the English pay phrases were already exempt) | A skill made of the coded words no longer counts as lost; one retry when a proposal keeps an agentic term; hint fixed; French pay phrases exempt; **Accepter quand même** lets the recruiter keep a refused proposal | 5 invented dev briefs, 4 with a flagged term: 3 rewritten. Adam's case (« autonome ») is no longer blocked by "skill lost" or a synonym, but the retry (« organiser son travail ») is refused by the meaning check (NLI 0.12); the recruiter sees why and can keep it |
| 4. Bias audit 0 on the top applicant | Run on all 10 dev CVs × 4 offers, ranks 1 to 59: names and an unexplained gap never move the score at any rank; « Congé parental » and sabbatical still moved 2 CVs, at every rank: the leave line was ignored as a job but shifted the NER context, so a skill appeared or vanished | A1 removes leave headings before reading; the audit page runs **the six variants** on any applicant in one job | G2/G3 identical to G1: 8 → **10 of 10** CVs; 60/60 applicants' profiles unchanged |
| 5a. Empty letter summary | Same cause as the A7 bug | Factual fallback, NLI-checked | 12/12 empty dev cases filled; real dev CVs: résumé never empty |
| 5b. Wrong ESCO codes | Skills, not occupations: ESCO 1.2 lacks most ML vocabulary, so LLMs → learning management systems, Transformers → electrical machines, LSTM, Dense Retrieval → repossession, autonomie → patient autonomy. Job titles are within the dev gold (AI titles → ICT intelligent systems designer, ISCO 2511) | Reviewed overrides, checked before any match (`resources/a1/esco_overrides.json`): 33 terms left "not in ESCO", 1 alias | Dev CV link gold: correct links 24 → 25 / 33, correct "not in ESCO" 80 → 84 / 86 |
| 5c. Generic letters | The "why this offer" paragraph was free motivation the CV cannot back: the NLI check removed it, leaving a CV recap | Subject line naming the offer; paragraph 1 must tie an offer mission or skill to a CV fact; first-person factual fallback when < 2 sentences remain | see below |
| Next step 2 | — | Candidate side on the 5 real dev CVs (6 files): `scripts/real_dev_check.py`, outputs gitignored | see below |
| Next step 6 | — | Outside offers in a separate `live_offers` table: Apify export, PFE book folder, France Travail API (keys from the environment); candidates search them under **Autres sources** | Importers tested on fixtures; France Travail not called (needs keys) |

## Letters on the real dev CVs (6 files, 5 people)

Each CV is profiled, searched (A2), scored (A3), and its best offer gets an A4 application. Counts only;
the texts are personal data and stay in `data/` (gitignored).

| Letter sentences | Before | After |
|---|---|---|
| Written by the model | 24 | 22 |
| Removed by the NLI check | 15 | 11 |
| Kept (of which factual fallback) | 9 (0) | 13 (2) |
| Kept sentences naming the offer (company, title word or one of its skills) | 2 | 6 |
| Letters with fewer than 2 sentences | 3 of 6 | 1 of 6 |
| Letters with a subject line naming the offer | 0 of 6 | 6 of 6 |
| Résumé sections left empty | 0 | 0 |

The model is not deterministic across runs and 6 letters is a small sample: this shows the direction,
not a measured rate.

## Found in the browser check: masculine-only wording in French drafts

The draft prompt asks for text that addresses every gender, but a drafted test offer still read
« vous êtes prêt à apprendre ». `src/redacteur/genre.py` now adds the inclusive ending to the
adjectives chained right after « vous êtes / vous serez » (« prêt·e », « curieux·se, organisé·e »),
and leaves a word alone when the feminine is already given (« prêt(e) », « rigoureux et rigoureuse »).
It runs on French drafts only, not on offers the recruiter pastes. On 9 dev drafts (3 invented French
briefs × 3 seeds, `scripts/a6_genre_dev.py`) it changed 1 word, which was correct, and made no false
change. It missed 1 case, a noun phrase (« un excellent communicant »): noun phrases are left alone
on purpose, because adding the ending there would also change « un atout ».

The A6 counter now says how many proposals the recruiter kept with **Accepter quand même**, instead of
presenting them as checked.

## Not done

- France Travail was not called: it needs a free application on francetravail.io, which only the
  project owner can create.
- No test set was re-scored. The A4, A6 and A8 changes alter systems whose test is spent, so their
  test figures in `reports/` describe the previous version.
