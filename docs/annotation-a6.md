# A6 — Offer writer: evaluation protocol (spec 1.2, 7.5, 11.2)

Written on 2026-12-04, before any A6 output exists. Scope decision of the same day: the recruiter
journey is A6 → A7 → A8; A5 and A9 are left to "perspectives".

## What A6 does

1. **Rewrite** (main task, spec 7.5): take an existing offer, find every term of the agentic register
   with the lexicon, and propose a reformulation of each sentence that contains one, without changing
   what the offer asks for.
2. **Draft** (spec 1.2, "brief libre → offre structurée et inclusive"): turn a short recruiter brief
   into a structured offer (role, missions, profile, conditions), then pass it through step 1.

A6 never publishes: the recruiter accepts or rejects each proposed reformulation (spec 1.3).

## Lexicon (deliverable, `resources/a6/lexique_inclusif.csv`)

- About 150 FR and EN entries, each marked `agentique` or `communal`, matched as word stems.
- English entries start from the published list of Gaucher, Friesen & Kay (2011, *Journal of
  Personality and Social Psychology* 101(1)), the source the spec's literature refers to. French
  entries are Claude's adaptation of the same register (masculine/feminine forms of each stem); no
  validated French list exists, and the report says so.
- Each entry has a column `source` (`gaucher2011` or `adaptation`) and, for agentic entries, a
  suggested communal or neutral replacement.
- Terms whose meaning in tech offers is technical, not a register ("analyse" in "data analysis",
  "lead" in "tech lead" as a job title, "objective" in "objective function"), are handled by an
  exception list decided **on dev only**. The lexicon and its exceptions are frozen before the test.

## Scores

- **Gender-coded score** (spec 7.5) = agentic hits / (agentic + communal hits), per offer. Undefined
  when an offer has no marked term; those offers are reported separately.
- **Agentic density** = agentic hits per 1 000 words, defined for every offer.
- Both are reported on the original offer, after A6's rewrite, and the difference.

## Guards (the score alone can be gamed by deleting sentences)

- **Requirement preservation:** every ESCO skill found in the original offer (`offres.features.
  offer_skill_keys`) must still be found after the rewrite. Metric: skill recall (target 100 %).
- **Meaning preservation:** each rewritten sentence must be entailed by the original sentence
  (mDeBERTa NLI, original ⇒ rewrite, p ≥ threshold set on dev): the rewrite adds no claim. The
  reverse direction is recorded but not required, because removing an agentic claim ("leader" →
  "acteur reconnu") weakens the sentence by design; requirements lost that way are caught by the
  skill check. Set on dev (2026-12-04): with both directions, 37 of 87 proposals failed, mostly
  softened company descriptions. Reported: share of rewritten sentences that pass; the failing
  ones are shown to the recruiter, not applied.
- **Length:** words after / words before, reported.

## Sets

- Corpus: the 600 offers of `data/offers/corpus_2026-12-02.jsonl` (FR and EN; the one `other`
  language offer is excluded).
- **Dev**: 30 offers drawn with seed 2026. Lexicon exceptions, prompts and NLI settings are set here.
- **Test**: 50 other offers drawn with the same seed, disjoint from dev. Ids are written to
  `splits/a6.json` now; the text of the test offers is not opened until the test.
- **Briefs**: for each test offer, a deterministic brief built from its metadata only — title,
  contract, city, seniority and up to 5 ESCO skills found in it. The same recipe on the dev offers.
  The original offer is never shown to the drafting model.

## Metrics on test (run once, after the user's go)

| What | Metric | Target |
|---|---|---|
| Rewrite (50 offers) | gender-coded score and agentic density, before / after | agentic density −50 % or more |
| Rewrite | skill recall after rewrite | 100 % |
| Rewrite | NLI pass rate (original ⇒ rewrite) of proposed sentences | reported |
| Draft (50 briefs) | brief facts (title, contract, city, skills) present in the draft | ≥ 95 % |
| Draft | gender-coded score of the draft, with and without step 1 | reported (ablation) |
| Draft | invented specifics: salary, figures, tools or benefits not in the brief | Claude grades, reported |

The spec gives only "score before and after on 50 offers"; the −50 % density target is set here,
before the test, so that the result can be said to pass or fail. Invented specifics are graded by
Claude (disclosed), blind to the condition.

Model: qwen2.5 7B Q4 via Ollama (the A4 generator), temperature 0.3, seed 42, JSON schema. Frozen
with the prompts before the test.

## Dev decisions (2026-12-04, dev set only)

- Prompt v1 forced the offer's language and gave French examples only: English sentences received
  « acteur reconnu », French sentences inside English offers were translated. v2 writes in the
  sentence's own language, gives FR and EN examples, forbids added nuance ("in a collaborative
  manner") and same-register synonyms (« autonome » → « indépendant »).
- The lexicon hint for `challeng*` was "stimulating", which the model pasted as added praise; it is
  now "problems / issues (noun); complex (adjective)" (FR « enjeux / problématiques ; complexe »).
- Meaning check: original ⇒ proposal only (see Guards), threshold 0.5 kept — every accepted v2
  proposal has p ≥ 0.53; the rejected ones below 0.5 are real changes ("challenges" →
  "opportunities").
- Language guard: a proposal in the other language is rejected (one v2 case: an English bullet
  rewritten in French passed NLI at 0.99).
- List markers ("- ", "• ", "2. ") dropped by the model are restored before the checks.
- Known limit, left to the recruiter: forward entailment accepts the removal of a term without a
  replacement ("Lead and support projects" → "Support projects", « autonome, motivé » →
  « motivé »). The skill check catches it only when the term is part of an ESCO skill.
- Dev v2 result: 87 flagged sentences, 49 accepted (56 %), agentic density 6.1 → 2.7 (−56 %),
  skill recall 100 %. Outputs of v1 are kept in `data/a6/runs/dev_v1/` for the report.
