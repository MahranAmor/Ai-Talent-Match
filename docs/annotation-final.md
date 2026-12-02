# Final evaluation: how the answers are written

The answers for `scripts/eval_final.py` are written by Claude from each CV's own content (its
extracted text and, for links, its clickable link targets), before the pipeline is run on that
CV. The user does not label. These rules were fixed on the dev CVs, before any test CV was
opened; a test answer is never changed after the test run.

Files: `data/incoming/labels/` for dev, `data/incoming/labels/test/` for test (a separate
folder, so that no development script reads a test CV). Each holds `headings.json` (stage 2),
`entities.json` (stage 3) and `profiles.json` (stage 5); the first two follow
`docs/annotation-stage2.md` and the description inside `entities.json`.

## profiles.json, per CV

| Field | Rule |
|---|---|
| `name` | As written (case is ignored when scoring). |
| `email`, `phone` | As written; phones are compared on their last 8 digits. |
| `city` | Only when the contact block states where the candidate lives; else `null`. A city that appears only in an education or experience line does not count. |
| `github` | The login of the GitHub account the CV links to, in its text or behind a clickable link (`github.com/<login>/<repo>` counts as `<login>`); `null` if none. |
| `experiences` | Paid work and internships only: not volunteering, student clubs, associations, projects or competitions. |
| `.title` | The job title as written ("Stagiaire Machine Learning"). When the entry names only the kind of internship ("Stage d'été", "Technical Internship", "Projet de fin d'année"), that is the title. |
| `.employer` | The organisation as written, without the city ("Fernlab", not "Fernlab, Sfax"); `null` if none. |
| `.start`, `.end` | `YYYY-MM` when the CV gives a month, `YYYY` when it gives only a year, `present` for an ongoing entry. A single date ("Jul 2025") is both start and end. A range with one year ("Juin - Juillet 2025") takes that year for both months. |
| `.internship` | `true` for an internship (stage, PFE, PFA, intern, stagiaire, apprentice). |
| `.isco` | The accepted ISCO-08 unit groups for the title (docs/annotation-stage4.md, job titles); `[]` when the title names no job (an internship kind alone). |
| `formations` | Degrees and study programmes, including preparatory classes and the baccalaureate; not certificates or online courses. |
| `.degree`, `.school` | As written; `school` without the city when the city is a separate piece. |
| `.start`, `.end` | As for experiences; "expected 2027" is the end. |
| `languages` | Spoken languages with their level as written; programming languages are not languages. |

## Corrections

A dev answer corrected after a dev run is listed, with its reason, under `corrections` in that
`profiles.json`. Test answers are not corrected after the test run; a mistake found in one
afterwards is reported, not fixed.
