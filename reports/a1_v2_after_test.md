# A1 v2: changes after the closed test (development figures only)

The closed test (reports/final_test.md, tag `a1-frozen-v1`) was run once on 2026-12-02 and is
spent. Its main error was volunteering read as work: 24 extra experiences on 13 CVs, which also
made the months of work wrong in 7 of them. The fix below was **motivated by that test result**,
so the test CVs cannot measure it: it is measured on development data only, and a fresh test set
is needed before any v2 test figure can be claimed.

## Change

- Stage 2 (`segment.py`, stage2-0.3.0): a heading about student life or volunteering
  (associative, bénévolat, volunteering, extracurricular, leadership, engagement, activities,
  clubs, ...) opens an OTHER section even when it also says "experience"; a section opened by
  such a heading is never labelled EXPERIENCE.
- Stage 5 (`profile.py`, stage5-0.2.0): an entry that is a volunteer role (treasurer, member,
  chair, ambassador, ...) at a student organisation (IEEE branch, club, Enactus, Junior
  Entreprise, scouts, ...), or that says it is volunteering, is not a job: it adds no experience
  and no months of work. Internships are never dropped by this rule.

## Development measurements

| Check | Before | After |
|---|---|---|
| 20 synthetic dev CVs (Word) with a volunteering section under varied headings: experiences unchanged by the section | 11/20 | **20/20** |
| Same CVs: extra (volunteer) experiences | 27 | **0** |
| Same CVs: months of work and internships unchanged | 12/20 | **20/20** |
| Real dev CVs: line accuracy (stage 2) | 0.922 | **0.944** |
| Real dev CVs: experiences F1, months of work exact, usable profiles | 1.000, 1.000, 3/6 | 1.000, 1.000, 3/6 |
| Synthetic dev profiles (T00 dev, T05, T06): every stage 5 measure | 1.000 (employer T00 0.976) | unchanged |

Not changed: school and employer detection, the other main test error, which needs labelled
real CVs to train on.
