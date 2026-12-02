# TalentMatch AI

Agent A1 (Profileur): turns a single-column PDF or DOCX CV into a traceable, ESCO-coded profile.

## Setup (Windows)
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

CVs go in `data/train`, `data/dev` and `data/test`. They are personal data and are ignored by git.
