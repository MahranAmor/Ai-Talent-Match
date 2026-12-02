# Final evaluation: real dev CVs

Frozen pipeline (a1-frozen-v1), reference date 2026-12-01. 6 CVs scored.
Answers written by Claude from each CV's text (the user did not label); these CVs were used during development: optimistic figures.

| Stage | Measure | Score |
|---|---|---|
| 1 | CVs extracted | 6/6 |
| 2 | Line accuracy | 0.9437 |
| 2 | Section boundary F1 | 0.987 |
| 3 | JOB_TITLE: strict F1 (partial F1), 25 gold | 0.595 (0.649) |
| 3 | ORGANIZATION: strict F1 (partial F1), 27 gold | 0.558 (0.698) |
| 3 | SCHOOL: strict F1 (partial F1), 16 gold | 0.690 (0.897) |
| 3 | DEGREE: strict F1 (partial F1), 14 gold | 0.800 (0.933) |
| 4 | ISCO-08 3 digits (experiences found) | 1.000 (9/9) |
| 5 | Invariants OK | 1.000 |
| 5 | Name | 1.000 |
| 5 | Email | 1.000 |
| 5 | Phone | 1.000 |
| 5 | City | 1.000 |
| 5 | GitHub attached correctly (target >= 0.90) / wrong attachments | 1.000 (4/4) / 0 |
| 5 | Experiences: precision / recall / F1 | 1.000 / 1.000 / 1.000 |
| 5 | Experience title (found ones) | 1.000 |
| 5 | Experience employer (found ones) | 0.800 |
| 5 | Experience internship flag (found ones) | 1.000 |
| 5 | Experience start month (found ones) | 1.000 |
| 5 | Experience end month (found ones) | 1.000 |
| 5 | Formations: precision / recall / F1 | 1.000 / 1.000 / 1.000 |
| 5 | Formation degree / school (found ones) | 1.000 / 0.812 |
| 5 | Months of work exact (mean abs. error) | 1.000 (0.0) |
| 5 | Months of internships exact (mean abs. error) | 1.000 (0.0) |
| 5 | Languages: precision / recall | 1.000 / 1.000 |
| End to end | **Profiles usable without correction** (target >= 0.70) | **0.500** (3/6; a CV the pipeline rejects is not usable) |
| Latency | Seconds per CV: median / p95 / max (target p95 < 15 s), 1-2 pages | 12.5 / 22.3 / 22.3 |

Scored in 177s. Per-CV mistakes: data/incoming/labels/dev_errors.md (gitignored).
