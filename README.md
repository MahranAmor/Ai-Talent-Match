# TalentMatch AI — Agent A1 (Profileur)

A1 turns one CV (native PDF or DOCX) into a `CandidateProfile`: a Pydantic object coded in ESCO
and ISCO-08, where every extracted value carries the character span it comes from. It is
deterministic (same file, same profile; the file's SHA-256 is recorded), it never invents a
field (missing values stay `null`) and it never rephrases the CV. Specification:
`A1-Agent-Profileur-specification-technique.md`.

## Scope

- **In:** single-column, ATS-style CVs, as native PDF or DOCX, in French or English.
- **Out, by decision (2026-11-07):** two-column layouts and scanned CVs. They are detected and
  rejected with an explicit status (`unsupported_two_columns`, `unsupported_scanned`), never
  read in a wrong order. There is no OCR fallback.

## Setup (Windows)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu121
.venv\Scripts\python -m pip install -e ".[dev,ner,link]"
.venv\Scripts\python -m pytest
```

The trained models and ESCO files live in `data/` (not in git; their hashes are in
`reports/frozen_models.md`): `data/models/` (CRF, skill dictionary, NER model `ner_mdeberta`,
ESCO encoder `e5_esco` and its indexes, `esco_link.json`) and `data/esco/` (ESCO skills and
occupations).

## Use

```powershell
.venv\Scripts\python scripts\profile_cv.py cv.pdf [more.docx ...] [--date 2026-12-01] [--out data\profiles_out]
    [--store data\runs]   # also write each stage's output: data\runs\<sha256>\stage1.json ... stage5.json
    [--rerank]            # ESCO cross-encoder (slower; must be recalibrated for the current encoder)
    [--github]            # enrich with the public GitHub API: sends the CV's GitHub login to api.github.com
```

```python
from profileur.pipeline import profile_cv
profile = profile_cv("cv.pdf")          # raises ProfileError for an out-of-scope or empty file
print(profile.model_dump_json(indent=1))
```

## The five stages

| Stage | Module | Method |
|---|---|---|
| 1. Extraction | `extract.py`, `extract_docx.py` | PyMuPDF (text, fonts, positions, rules, clickable links); python-docx for DOCX (styles) |
| 2. Sections | `segment.py` | CRF over line features (size, bold, gaps, heading words) |
| 3. Entities | `entities.py`, `ner.py` | Regex and phone/date parsers; ESCO skill dictionary (Aho-Corasick); fine-tuned mDeBERTa-v3 NER with rule filters |
| 4. ESCO / ISCO | `link_esco.py`, `profile.py` | Exact label match, then multilingual-e5 fine-tuned on ESCO, NIL threshold; job titles reranked by the CV's skills |
| 5. Profile | `profile.py`, `github.py` | Entries and dates, months of work and internships, evidence tiers (demontre / pratique / declare), languages, city, optional GitHub |

## Evaluation

Development reports are in `reports/` (stage 2: `stage2.md`; stage 4: `stage4_rerank.md`,
`stage4_titles.md`; final: `final_dev.md`). Reports that quote real CVs stay local (gitignored).
The final evaluation on the closed real test CVs runs once, on the frozen tag `a1-frozen-v1`:

```powershell
.venv\Scripts\python scripts\eval_final.py --group dev
.venv\Scripts\python scripts\eval_final.py --group test --open-test   # once, at the end
```

## Data and privacy

CVs are personal data: `data/` is gitignored, and no CV or real-CV report is ever committed.
Real CVs are split by person (`splits/real.json`); the test CVs stay closed until the final run.
GPU training ran on Kaggle with public ESCO data and synthetic CVs only
(`scripts/prepare_e5_esco.py`, `scripts/prepare_ner_kaggle.py`).
