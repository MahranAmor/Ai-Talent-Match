# Stage 4: job titles -> ESCO occupations -> ISCO-08

78 job titles (synthetic dev roles in French and English, and the titles found in the real
dev CVs) and 5 extracted "titles" that are not job titles ("Stage d'été", "Technical Internship").
Answers decided by Claude (docs/annotation-stage4.md); titles linked without seniority words.
The skill weight and threshold are chosen on these titles: development figures.

| Skill weight | ISCO 3 digits (no threshold) | ISCO 4 digits | Occupation acc@1 |
|---|---|---|---|
| 0.0 | 0.667 | 0.667 | 0.590 |
| 0.01 | 0.679 | 0.679 | 0.603 |
| 0.02 | 0.692 | 0.692 | 0.603 |
| 0.03 | 0.731 | 0.731 | 0.615 |
| 0.05 | 0.782 | 0.782 | 0.667 |
| 0.08 | 0.782 | 0.782 | 0.654 |
| 0.12 | 0.795 | 0.782 | 0.654 |

Chosen: skill weight **0.12**, threshold **0.0**: ISCO 3 digits **0.795** (target >= 0.80), 4 digits 0.782, 0 real titles left unlinked, 5/5 non-titles left unlinked.

## Errors (chosen setting)

- `Actuaire tarification` (CV skills in ESCO: 4): got pricing specialist (2431.14), label similarity 0.422; expected actuarial consultant (2120.1) / insurance rating analyst (2413.1.2)
- `Computer Vision Engineer` (CV skills in ESCO: 2): got camera operator (3521.1.3), label similarity 0.779; expected ICT intelligent systems designer (2511.10)
- `Computer Vision Intern (end-of-studies project)` (CV skills in ESCO: 2): got 3D modeller (2166.1), label similarity 0.569; expected ICT intelligent systems designer (2511.10)
- `Data Intern` (CV skills in ESCO: 7): got database designer (2521.2), label similarity 0.510; expected data analyst (2511.2) / data scientist (2511.3)
- `Deep Learning Intern (end-of-studies project)` (CV skills in ESCO: 5): got chief information officer (1330.2), label similarity 0.476; expected ICT intelligent systems designer (2511.10)
- `Doctorant et assistant d'enseignement` (CV skills in ESCO: 11): got zoo educator (5113.1.3), label similarity 0.732; expected university research assistant (2310.1.41) / university teaching assistant (2310.1.42) / assistant lecturer (2310.1.5)
- `Ingénieur deep learning principal, parole` (CV skills in ESCO: 2): got knowledge engineer (2529.8), label similarity 0.577; expected ICT intelligent systems designer (2511.10) / language engineer (2152.1.4)
- `Ingénieure vision par ordinateur` (CV skills in ESCO: 2): got automated optical inspection operator (7543.1), label similarity 0.798; expected ICT intelligent systems designer (2511.10)
- `Lead Deep Learning Engineer, Speech` (CV skills in ESCO: 2): got knowledge engineer (2529.8), label similarity 0.561; expected ICT intelligent systems designer (2511.10) / language engineer (2152.1.4)
- `Pricing Actuary` (CV skills in ESCO: 5): got pricing specialist (2431.14), label similarity 0.650; expected actuarial consultant (2120.1) / insurance rating analyst (2413.1.2)
- `Reinsurance Analyst Intern` (CV skills in ESCO: 3): got insurance risk consultant (3321.2), label similarity 0.782; expected insurance rating analyst (2413.1.2) / actuarial consultant (2120.1)
- `SOC Analyst Intern` (CV skills in ESCO: 7): got ICT system analyst (2511.12), label similarity 0.631; expected ICT security administrator (2529.5) / ICT resilience manager (2529.4)
- `Stagiaire analyste SOC` (CV skills in ESCO: 7): got ICT system analyst (2511.12), label similarity 0.639; expected ICT security administrator (2529.5) / ICT resilience manager (2529.4)
- `Stagiaire en tests d'intrusion` (CV skills in ESCO: 7): got ICT integration tester (2519.6.3), label similarity 0.463; expected ethical hacker (2529.3)
- `Stagiaire en vision par ordinateur (projet de fin d'études)` (CV skills in ESCO: 2): got computer-aided design operator (3118.3.5), label similarity 0.473; expected ICT intelligent systems designer (2511.10)
- `Stagiaire sécurité mobile` (CV skills in ESCO: 7): got mobile devices technician (7422.3), label similarity 0.479; expected ICT security administrator (2529.5) / ethical hacker (2529.3) / chief ICT security officer (2529.1)
