# Stage 2: section segmentation

Train: 144 CVs (7379 lines): T00 train profiles + T01-T04 (weighted x5).
Dev: T00 dev (40 CVs), T05 (6 CVs), T06 (6 CVs), real dev (6 CVs). T05 and T06 are styles never seen in training.
The heading dictionary is learned from the training CVs' section titles only.
Real dev: 6 friends' CVs (5 people), labels in data/incoming/labels/headings.json.
Settings and the saved CRF variant are chosen on the mean of line accuracy and boundary F1 over all dev groups,
real dev included, because synthetic dev alone no longer separates the models. Every dev score is therefore optimistic;
the closed test sets (T00 test profiles, templates T07-T08, future real CVs) give the final numbers.

Saved CRF variant: **CRF + style + content + robust** (c1=0.5, c2=0.1).

Targets (spec 9.1): line accuracy >= 0.92, boundary F1 >= 0.85.

| Model | Settings (chosen on dev) | T00 dev: accuracy / boundary F1 | T05: accuracy / boundary F1 | T06: accuracy / boundary F1 | real dev: accuracy / boundary F1 | Selection score: mean of accuracy and boundary F1 (all dev) |
|---|---|---|---|---|---|---|
| Rules v1: dictionary + heading look | - | 0.849 / 0.923 | 0.833 / 1.000 | 0.416 / 0.791 | 0.944 / 0.949 | 0.838 |
| Rules v2: + one heading style per CV | - | 1.000 / 1.000 | 0.833 / 1.000 | 0.889 / 1.000 | 0.944 / 0.987 | 0.957 |
| Rules v3: + unknown titles named by content | - | 1.000 / 1.000 | 0.996 / 1.000 | 1.000 / 1.000 | 0.922 / 0.987 | 0.988 |
| Logistic regression | C=10.0 | 0.985 / 0.963 | 0.929 / 0.941 | 0.975 / 0.952 | 0.651 / 0.652 | 0.881 |
| CRF, layout clues only (no dictionary) | c1=0.01, c2=0.01 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.794 / 0.850 | 0.955 |
| CRF | c1=0.01, c2=0.1 | 0.998 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.850 / 0.947 | 0.974 |
| CRF + style and title-above clues | c1=0.01, c2=0.5 | 1.000 / 1.000 | 0.907 / 1.000 | 0.986 / 1.000 | 0.885 / 0.962 | 0.967 |
| CRF + style and title-above clues, robust (no exact measurements) | c1=0.01, c2=0.5 | 1.000 / 1.000 | 0.851 / 1.000 | 0.900 / 0.986 | 0.882 / 0.987 | 0.951 |
| CRF + style, title-above and content clues, robust | c1=0.5, c2=0.1 | 1.000 / 1.000 | 0.970 / 1.000 | 1.000 / 1.000 | 0.922 / 0.987 | 0.985 |
| CRF + style, title-above and content clues, robust, unknown titles in training (cross-fitted) | c1=0.01, c2=0.01 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.895 / 0.981 | 0.984 |

## CRF: F1 per label on dev

(– = the label does not occur in that group)

| Label | T00 dev | T05 | T06 | real dev |
|---|---|---|---|---|
| CONTACT | 1.000 | 1.000 | 1.000 | 0.913 |
| SUMMARY | 1.000 | 0.632 | – | 0.930 |
| EXPERIENCE | 1.000 | 0.960 | 1.000 | 1.000 |
| EDUCATION | 1.000 | 0.980 | 1.000 | 0.753 |
| SKILLS | 1.000 | 1.000 | 1.000 | 1.000 |
| PROJECT | 1.000 | 1.000 | 1.000 | 0.888 |
| LANGUAGE | 1.000 | 1.000 | 1.000 | 1.000 |
| OTHER | 1.000 | 0.857 | 1.000 | 0.714 |
| SECTION_HEADER | 1.000 | 1.000 | 1.000 | 0.987 |

## CRF: strongest clues for SECTION_HEADER

- `style_head`: +4.71
- `section_title:none`: +1.19
- `section_content:none`: +1.19
- `big_gap`: +1.07
- `-1:content:none`: +1.03
- `short`: +0.84
- `+1:has_year`: +0.65
- `+1:content:none`: +0.58
- `+1:family:none`: +0.49
- `one_word`: +0.23
- `rule_below`: +0.21
- `bigger`: +0.20

## CRF: most likely label transitions

- EXPERIENCE -> EXPERIENCE: +4.11
- PROJECT -> PROJECT: +3.83
- CONTACT -> CONTACT: +3.15
- SKILLS -> SKILLS: +3.00
- EDUCATION -> EDUCATION: +2.89
- SUMMARY -> SUMMARY: +2.59
- OTHER -> OTHER: +0.44
- SECTION_HEADER -> LANGUAGE: +0.18

## Heading dictionary learned from training titles (53 words)

about (SUMMARY), academic (EDUCATION), academique (EDUCATION), awards (OTHER), background (EDUCATION), benevolat (OTHER), certificates (OTHER), certifications (OTHER), certificats (OTHER), competences (SKILLS), competencies (SKILLS), core (SKILLS), diplomes (EDUCATION), distinctions (OTHER), education (EDUCATION), employment (EXPERIENCE), etudes (EDUCATION), experience (EXPERIENCE), experiences (EXPERIENCE), formation (EDUCATION), history (EXPERIENCE), honours (OTHER), language (LANGUAGE), languages (LANGUAGE), langues (LANGUAGE), licenses (OTHER), linguistiques (LANGUAGE), me (SUMMARY), obtenues (OTHER), outils (SKILLS), parlees (LANGUAGE), prix (OTHER), profil (SUMMARY), profile (SUMMARY), projects (PROJECT), projets (PROJECT), propos (SUMMARY), publications (OTHER), realisations (PROJECT), resume (SUMMARY), significatifs (PROJECT), skills (SKILLS), stack (SKILLS), summary (SUMMARY), tech (SKILLS), technical (SKILLS), technique (SKILLS), techniques (SKILLS), technologies (SKILLS), tools (SKILLS), training (EDUCATION), volunteering (OTHER), work (EXPERIENCE)

Model saved to `data/models/stage2_crf.pkl`. Total time 159s.
