# Stage 4: job titles -> ESCO occupations -> ISCO-08

78 job titles (synthetic dev roles in French and English, and the titles found in the real
dev CVs) and 5 extracted "titles" that are not job titles ("Stage d'été", "Technical Internship").
Answers decided by Claude (docs/annotation-stage4.md); titles linked without seniority words.
The skill weight and threshold are chosen on these titles: development figures.

| Skill weight | ISCO 3 digits (no threshold) | ISCO 4 digits | Occupation acc@1 |
|---|---|---|---|
| 0.0 | 0.615 | 0.615 | 0.577 |
| 0.01 | 0.744 | 0.705 | 0.641 |
| 0.02 | 0.731 | 0.692 | 0.615 |
| 0.03 | 0.718 | 0.679 | 0.603 |
| 0.05 | 0.705 | 0.667 | 0.577 |
| 0.08 | 0.705 | 0.667 | 0.577 |
| 0.12 | 0.679 | 0.641 | 0.551 |

Chosen: skill weight **0.01**, threshold **0.0**: ISCO 3 digits **0.744** (target >= 0.80), 4 digits 0.705, 0 real titles left unlinked, 5/5 non-titles left unlinked.

## Errors (chosen setting)

- `Actuaire tarification` (CV skills in ESCO: 4): got actuarial assistant (3314.1), label similarity 0.863; expected actuarial consultant (2120.1) / insurance rating analyst (2413.1.2)
- `Cloud Infrastructure Engineer` (CV skills in ESCO: 4): got communication infrastructure maintainer (7422.1), label similarity 0.885; expected ICT system architect (2511.13) / ICT system administrator (2522.1) / ICT network architect (2523.2)
- `Computer Vision Engineer` (CV skills in ESCO: 3): got computer hardware engineering technician (3114.1.2), label similarity 0.873; expected ICT intelligent systems designer (2511.10)
- `Computer Vision Intern (end-of-studies project)` (CV skills in ESCO: 3): got 3D modeller (2166.1), label similarity 0.854; expected ICT intelligent systems designer (2511.10)
- `Data Intern` (CV skills in ESCO: 7): got chief data officer (1330.1), label similarity 0.851; expected data analyst (2511.2) / data scientist (2511.3)
- `Ingénieur deep learning` (CV skills in ESCO: 3): got knowledge engineer (2529.8), label similarity 0.885; expected ICT intelligent systems designer (2511.10)
- `Ingénieur deep learning principal, parole` (CV skills in ESCO: 3): got knowledge engineer (2529.8), label similarity 0.869; expected ICT intelligent systems designer (2511.10) / language engineer (2152.1.4)
- `Ingénieur logiciel` (CV skills in ESCO: 9): got application engineer (2149.2), label similarity 0.897; expected software developer (2512.3) / ICT application developer (2514.2) / software architect (2512.2)
- `Ingénieure vision par ordinateur` (CV skills in ESCO: 3): got computer-aided design operator (3118.3.5), label similarity 0.888; expected ICT intelligent systems designer (2511.10)
- `Mobile Security Intern` (CV skills in ESCO: 5): got mobile devices technician (7422.3), label similarity 0.857; expected ICT security administrator (2529.5) / ethical hacker (2529.3) / chief ICT security officer (2529.1)
- `Network Engineer` (CV skills in ESCO: 3): got ICT network technician (3513.2), label similarity 1.000; expected ICT network engineer (2523.3) / ICT network architect (2523.2) / ICT network administrator (2522.1.1)
- `Penetration Testing Intern` (CV skills in ESCO: 7): got ICT integration tester (2519.6.3), label similarity 0.863; expected ethical hacker (2529.3)
- `Pricing Actuary` (CV skills in ESCO: 4): got pricing specialist (2431.14), label similarity 0.880; expected actuarial consultant (2120.1) / insurance rating analyst (2413.1.2)
- `SOC Analyst Intern` (CV skills in ESCO: 7): got mergers and acquisitions analyst (2413.1.4), label similarity 0.857; expected ICT security administrator (2529.5) / ICT resilience manager (2529.4)
- `Stagiaire analyste SOC` (CV skills in ESCO: 8): got chief data officer (1330.1), label similarity 0.853; expected ICT security administrator (2529.5) / ICT resilience manager (2529.4)
- `Stagiaire de recherche en deep learning` (CV skills in ESCO: 6): got research engineer (2149.2.8), label similarity 0.853; expected ICT intelligent systems designer (2511.10) / data scientist (2511.3)
- `Stagiaire en tests d'intrusion` (CV skills in ESCO: 8): got ICT integration tester (2519.6.3), label similarity 0.878; expected ethical hacker (2529.3)
- `Stagiaire en vision par ordinateur (projet de fin d'études)` (CV skills in ESCO: 3): got computer-aided design operator (3118.3.5), label similarity 0.862; expected ICT intelligent systems designer (2511.10)
- `Stagiaire ingénieure back-end` (CV skills in ESCO: 7): got application engineer (2149.2), label similarity 0.883; expected software developer (2512.3)
- `Stagiaire sécurité mobile` (CV skills in ESCO: 6): got mobile devices technician (7422.3), label similarity 0.870; expected ICT security administrator (2529.5) / ethical hacker (2529.3) / chief ICT security officer (2529.1)
