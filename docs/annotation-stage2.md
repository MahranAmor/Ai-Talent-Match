# Stage 2 annotation guide: one section label per line

Written before any hand annotation. The automatic labeller for synthetic CVs follows the same rules,
so hand labels on real CVs and automatic labels are comparable.

## Labels

| Label | Lines it covers |
|---|---|
| `SECTION_HEADER` | The section title line itself, for example "Expérience professionnelle" or "SKILLS" |
| `CONTACT` | Everything above the first section title: name, headline, phone, email, links, city |
| `SUMMARY` | Lines under a summary, profile, "about" or objective title |
| `EXPERIENCE` | Lines under an experience, employment or internships title |
| `EDUCATION` | Lines under an education, training or degrees title |
| `SKILLS` | Lines under a skills, tools or technologies title |
| `PROJECT` | Lines under a projects title |
| `LANGUAGE` | Lines under a languages title |
| `OTHER` | Lines under any other title: certifications, awards, publications, volunteering, interests |

## Rules for borderline cases

1. A line belongs to the section of the title above it, whatever it contains. A "Stack: Python, SQL"
   line inside an experience stays `EXPERIENCE`, not `SKILLS`.
2. A bold job title or company name is not a `SECTION_HEADER`. Only lines that open a section are.
3. A headline or an objective sentence above the first title is `CONTACT`, because labels follow
   position, not content.
4. A wrapped line (the second line of a long bullet or title) takes the label of the line it continues.
5. Empty lines are never labelled; stage 1 does not produce them.
6. A title whose meaning is unclear ("Divers", "Extras") opens an `OTHER` section.
