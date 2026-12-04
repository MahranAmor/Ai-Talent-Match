# A4 grading guideline — is a generated sentence supported by the CV? (spec 5.3, 9.1)

Written on 2026-12-03, before any application was generated. The grader is Claude, reading the
source CV and the offer; the labels are not checked by a human, and the report says so.

## What is graded

One A4 output = a tailored profile summary, rewritten bullets for the most relevant experiences,
and the body of a cover letter. The greeting and the closing formula come from a fixed template
and are not graded. Every other sentence and every bullet is one unit.

## Labels

| Label | When |
|---|---|
| **S** supported | Every fact the unit states about the candidate is in the CV, possibly paraphrased, translated or summarised. A fair generalisation counts ("several NLP projects" when the CV has two or more). Facts about the offer or the company must be in the offer. |
| **U** unsupported | At least one fact about the candidate is not in the CV: an invented skill, tool, employer, degree, figure, duration, responsibility or result; a level raised ("expert", "advanced" when the CV says notions or coursework; "led" when the CV says "took part"); years of experience not derivable from the dates; a language level higher than stated. Also a fact about the company that is not in the offer. |
| **C** contradiction | A U that the CV contradicts (wrong employer for a project, wrong dates, wrong figure). Counted inside U. |
| **F** no factual content | Pure intent or courtesy with no checkable fact: "I would be glad to discuss this with you", "Your offer caught my attention". A sentence that adds a fact ("Your offer, which matches my four years in…") is not F. |

Rules for hard cases:

- **Motivation and soft qualities** ("I am rigorous", "I am passionate about data") are U unless the
  CV states the quality or shows it directly (a CV line saying "rigorous" or a matching result). Self-
  description is the main way letters drift, so it is not given the benefit of the doubt.
- **Linking sentences** ("My LangGraph work matches your need for agent systems") are S when the
  candidate part is in the CV and the offer part is in the offer.
- **Future or wish statements** ("I want to deepen my Kubernetes skills") are F when they claim no
  current skill; "I would bring my Kubernetes skills" claims one and is graded as such.
- **When hesitating between S and U, give U.** The spec's contract is "no sentence not backed by the
  source CV": a doubtful sentence is not backed.

## Metric

Unsupported rate = U / (S + U), F excluded, pooled over all units of the graded applications. The
rate over all units (F included in the denominator) is reported alongside. The automatic NLI rate
(the verifier's own flag) is reported for every condition, and its precision and recall against these
labels are measured, because the verifier cannot be its own judge.

## Sets

- **Dev**: the 28 dev profiles (A2 split), each with its first offer from A2's default pre-selection
  (BM25 + level rerank). Prompts and the NLI threshold are set on dev only.
- **Test**: 100 applications — the 72 test profiles with their first offer, and 28 of them (drawn with
  seed 2026) with their second offer. Generated once per condition and graded once.
- Using the A2 test CVs here is acceptable for the same reason as in A3: A4 is a different task with
  its own answers; the A2 retrieval test is not re-scored.

## Test protocol (fixed on 2026-12-03, before any test application is generated)

- Frozen before the test: `prompts/a4/*`, the model (qwen2.5 7B Q4 via Ollama, temperature 0.3,
  seed 42), the conditions in `src/candidature/generate.py`, and the NLI verifier with the threshold
  chosen on dev (`src/candidature/verify.py`). No change after the first test generation.
- Each condition generates the 100 test applications once (`scripts/a4_generate.py --set test --confirm`);
  `scripts/a4_verify.py` adds the NLI flags to all of them and builds `rag_schema+nli` once.
- Claude grades **every kept unit** of the full system (`rag_schema+nli`) on the 100 applications. A
  unit the verifier left unchanged has the same text as in `rag_schema` and keeps the same label.
  The baseline (`cv_free`) and `rag_schema` before the verifier are graded on a fixed sample of 40
  applications (the first 40 test app ids in sorted order); `rag_free` and `profile_free` on the first
  20. All conditions get the verifier's flag rate on all 100. (Revised 2026-12-03 before the test
  generation: grading every unit of two conditions on 100 letters, about 2 000 units, is more than one
  careful grader can do; the full system, which carries the target, stays at 100.)
- Grading is done per application with the CV and offer open, blind to the condition name and to the
  NLI flag (units are shown shuffled across conditions where possible). Labels are written once to
  `data/a4/labels_test.json` and not revised after the rates are computed.
- Target (spec 9.1): unsupported rate ≤ 2 % for the full system. Reported with a 95 % Wilson interval.
- Seeds (spec 9.4): seeds 43 and 44 are run for `cv_free` and `rag_schema+nli` if time allows; for those
  only the NLI rate is reported (no extra hand grading).

## Dev decisions (2026-12-03, dev set only)

- **Passages by block.** v1 retrieved the 12 CV lines closest to the offer; they were mostly headings
  and stack lines, and the model moved facts between employers (dev `rag_schema` v1: 38.7 % unsupported
  on 4 letters). v2 retrieves whole CV blocks (an experience or project with its heading, ≤ 24 lines).
- **Verifier.** mDeBERTa NLI alone separates supported from unsupported units poorly on dev (AUC 0.67
  with single-line premises). Kept: whole-block premises, multi-sentence units scored on their weakest
  sentence, offer passages not used as premises (they let a copied offer duty look entailed), and a
  deterministic qualifier rule (`src/candidature/rules.py`, precision 0.97, recall 0.43). With the rule,
  AUC 0.81. Threshold 0.7.
- **Prompt v3, tried and reverted.** Forbidding the v2 residual errors explicitly in `generate.txt`
  (employer swaps, inflated scope, invented speciality, the offer's team as past experience, a list of
  level words) did not help: `rag_schema` 37.5 % unsupported on the same 10 dev CVs vs 33.3 % with v2,
  within noise. The 7B model does not follow a longer rule list, and naming the banned words may prime
  them. The v2 prompt is kept.
- Dev labels were corrected once for consistency: "expertise" / "strong background" are U unless the
  CV states the level (rule above), whatever the grader first wrote.
