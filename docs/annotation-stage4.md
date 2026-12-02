# Stage 4 annotation guideline: linking CV skill mentions to ESCO

Written before the first annotation. It decides the borderline cases in advance.

## Data
- 150 skill mentions drawn at random (fixed seed) from the distinct skills that stages 1-3 find in
  the **real dev CVs**. The real test CVs are not read; their mentions get annotated once, at the
  final evaluation, with this same guideline.
- These dev CVs were already used to fix errors in stage 4 (ROC, HTML, Microsoft SQL Server). So
  this set measures the development state. It isn't an unbiased final result.
- The annotator is Claude (the user does not label). Every decision is written with a short reason,
  so it can be checked and corrected.

## What to decide for each mention
One of three answers:
1. **ESCO**: one or more concepts that name *the same skill* as the mention. Several are accepted
   when ESCO has near-duplicates (for example "Python (computer programming)" and "use Python").
   The system is right if its first choice is any of them.
2. **Not in ESCO**: the mention is a real skill, but no ESCO concept names the same skill.
3. **Not a skill**: an extraction error, such as a sentence fragment ("de données"), a project or
   product the candidate built, a company, or a metric. These are left out of the linking scores and
   counted separately as stage 3 noise.

## Borderline cases
- **A specific tool absent from ESCO is not in ESCO**, even when a broader concept exists:
  PyTorch is *not* "machine learning", and LangGraph is *not* "artificial intelligence". Forcing it
  onto the parent would lose the information the profile needs (spec 6.3).
- **A family name links to its concept**: "Deep Learning" goes to "deep learning", and "bases de
  données" goes to "database" or "databases", whatever the language of the mention.
- **ESCO's own alternative labels count**: if ESCO lists the mention as an alternative label of a
  concept, that concept is right ("NLP" goes to "natural language processing"), unless the context
  of the CV clearly means something else.
- **Named in the description**: if the description of an ESCO concept names the mention as part
  of its scope, that concept is right ("MapReduce" goes to "Hadoop", whose description names
  MapReduce). The mention itself must be named, not a narrower kind of it: "multi-agent systems"
  goes to "principles of artificial intelligence", but "graph neural networks" is not in ESCO,
  even though "neural networks" is named there.
- **Metrics, datasets and the candidate's own projects or models are not skills**: F1, ROC-AUC,
  Precision@k, PTB-XL, "Late Delivery Prediction", a model the candidate built.
- **Published models and libraries are tools** (DistilBERT, YOLOv8, Qwen2.5): they are skills, and
  are not in ESCO unless ESCO names them.
- **Context decides acronyms**: the CV line is shown. If the line shows the acronym means something
  else, the answer follows the line.
- **Programming languages**: the concept for the language itself (for example "Java (computer
  programming)"), not "use object-oriented programming".
- **Tasks and methods** ("data extraction", "predictive modelling", "performance evaluation") link
  to an ESCO concept only if its meaning is the same, not merely related. "Model evaluation" is
  not "evaluate performance of employees".
- **Too generic** mentions that are still skills ("AI", "Learning") follow the same rules. "AI"
  goes to "artificial intelligence". A lone word with no clear skill meaning is "not a skill".

## Job titles -> ESCO occupations (ISCO-08)
Written before annotating the titles.
- The answer is the ESCO occupation a recruiter would file the job under. Seniority and internship
  words are not part of the job: "Senior Data Engineer" and "Data Engineering Intern" are both data
  engineering, so they get the same occupation.
- Several occupations are accepted when ESCO has near-duplicates of the same job. The score that
  matters is ISCO at 3 digits (spec 6.6), so a near-duplicate in the same unit group is equally right.
- **Not in ESCO**: no occupation names this job, for example a recent job like "prompt engineer".
- **Not a job title**: an extraction error, such as an employer name, a project name, or a phrase
  like "de bases de données". These are left out of the scores and counted separately.
- Domain words decide: an "AI engineer" or "machine learning engineer" is the occupation that ESCO
  uses for building learning systems, if it has one, and not "software developer" when a closer
  occupation exists.

## How candidates are shown
For each mention the sheet lists candidates in alphabetical order, without scores or ranks:
- the owners of an exact label;
- the 10 best dense candidates;
- up to 5 concepts with a label containing every word of the mention.

The annotator may also search ESCO for any other concept.
