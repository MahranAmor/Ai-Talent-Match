# Final evaluation: real test CVs

Frozen pipeline (a1-frozen-v1), reference date 2026-12-01. 13 CVs scored.
Answers written by Claude from each CV's text (the user did not label); the test CVs were closed until this single run.

| Stage | Measure | Score |
|---|---|---|
| 1 | CVs extracted | 13/13 |
| 2 | Line accuracy | 0.7507 |
| 2 | Section boundary F1 | 0.905 |
| 3 | JOB_TITLE: strict F1 (partial F1), 56 gold | 0.390 (0.537) |
| 3 | ORGANIZATION: strict F1 (partial F1), 53 gold | 0.357 (0.556) |
| 3 | SCHOOL: strict F1 (partial F1), 29 gold | 0.478 (0.652) |
| 3 | DEGREE: strict F1 (partial F1), 29 gold | 0.727 (0.848) |
| 4 | ISCO-08 3 digits (experiences found) | 0.615 (8/13) |
| 5 | Invariants OK | 1.000 |
| 5 | Name | 1.000 |
| 5 | Email | 1.000 |
| 5 | Phone | 0.923 |
| 5 | City | 0.769 |
| 5 | GitHub attached correctly (target >= 0.90) / wrong attachments | 1.000 (5/5) / 0 |
| 5 | Experiences: precision / recall / F1 | 0.489 / 0.852 / 0.622 |
| 5 | Experience title (found ones) | 1.000 |
| 5 | Experience employer (found ones) | 0.609 |
| 5 | Experience internship flag (found ones) | 1.000 |
| 5 | Experience start month (found ones) | 1.000 |
| 5 | Experience end month (found ones) | 1.000 |
| 5 | Formations: precision / recall / F1 | 0.970 / 1.000 / 0.985 |
| 5 | Formation degree / school (found ones) | 0.938 / 0.562 |
| 5 | Months of work exact (mean abs. error) | 0.462 (18.9) |
| 5 | Months of internships exact (mean abs. error) | 0.846 (1.2) |
| 5 | Languages: precision / recall | 1.000 / 0.575 |
| End to end | **Profiles usable without correction** (target >= 0.70) | **0.000** (0/13; a CV the pipeline rejects is not usable) |
| Latency | Seconds per CV: median / p95 / max (target p95 < 15 s), 1-3 pages | 3.0 / 8.0 / 8.0 |

Scored in 81s. Per-CV mistakes: data/incoming/labels/test_errors.md (gitignored).
