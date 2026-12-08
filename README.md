# TalentMatch AI

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB) ![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white) ![Hugging Face](https://img.shields.io/badge/Hugging%20Face-FFD21E?logo=huggingface&logoColor=black) ![LightGBM](https://img.shields.io/badge/LightGBM-2E7D32) ![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white) ![Local only](https://img.shields.io/badge/runs-100%25%20local-6d28d9)

<p align="center"><img src="docs/img/home.jpg" width="100%" alt="TalentMatch AI home page: candidate and recruiter spaces"></p>

<details>
<summary><b>Recruiter view: explained ranking (A7)</b></summary>

<p align="center"><img src="docs/img/ranking.jpg" width="100%" alt="Applicants ranked for an offer, with the offer skills found and missing in each CV"></p>

<sub>The 60 applicants of the demo are invented people with generated CVs.</sub>
</details>

A local, multi-agent recruitment assistant for the Tunisian and French job markets, with two journeys:

- **Candidate:** a CV becomes a structured profile (A1), matched against 600 real job offers (A2), scored
  for fit with explained skill gaps (A3), then turned into a tailored application where every sentence is
  checked against the CV (A4).
- **Recruiter:** a brief becomes an inclusive job offer, or an existing offer is rewritten (A6); the
  applicants are ranked with explanations and verified summaries (A7); the ranking is audited for bias
  (A8).

Everything runs on one machine (RTX 4050, 6 GB) with local models only: no cloud API, no CDN, and the app
works offline. Specifications (French): `TalentMatch-AI-Cahier-des-charges.md` (project) and
`A1-Agent-Profileur-specification-technique.md` (A1). A5 (interview preparation) and A9 (interview
questions) are left as perspectives.

## Agents, benchmarks and results

Every agent was built on development data. Its test set was then opened once, with the settings
frozen beforehand, and scored once. Gold labels were written by Claude, following the guides in
`docs/annotation-*.md`. A human check of these labels is set up (see "Human check of the gold labels"
below) but not done yet, so for now the labels have not been checked by a human. Most targets of the specification are not
met; the reports say so and explain why.

| Agent | Role | Method | Benchmark (what was compared) | Chosen | Test result vs target | Report |
|---|---|---|---|---|---|---|
| **A1 Profileur** | CV (PDF, DOCX) → `CandidateProfile` coded in ESCO / ISCO-08 | PyMuPDF / python-docx extraction, CRF sections, regex + ESCO dictionary + fine-tuned mDeBERTa-v3 NER, multilingual-e5 fine-tuned on ESCO | Sections: 3 rule systems, logistic regression, 6 CRF variants. ESCO linking: e5 base vs fine-tuned, ± bge-reranker-v2-m3 (α, threshold). Job titles: skill weight 0 to 0.12 | Robust CRF with style and content clues; fine-tuned e5 without reranker; skill weight 0.12 | 13 real CVs: sections F1 0.905, latency p95 8 s (target < 15 s), but 0/13 profiles usable without correction (target ≥ 70 %). A v2 fix was checked on dev only | `reports/final_test.md`, `reports/a1_v2_after_test.md`, `reports/stage2.md`, `reports/stage4_*.md` |
| **A2 Offers** | Profile + filters → 50 offers out of 600 | **RRF of BM25 and dense e5-esco, then level rerank** | First evaluation: BM25, BGE-M3 dense, hybrid, LangGraph agent, each ± level rerank. Model benchmark: 3 encoders (BGE-M3, e5-base, e5-esco), dense alone or fused with BM25, ± level (14 runs) | BM25 + level rerank first (+10.9 % NDCG@10 on test, target +15 %), then RRF BM25 + e5-esco + level | Fresh sealed test (24 new profiles): NDCG@10 0.451 → **0.501 (+11.0 %, CI +3.2 to +23.5 %)**, Recall@50 0.715 → 0.818 | `reports/a2.md`, `reports/bench_a2.md`, `reports/bench_fresh.md` |
| **A3 Fit** | Score a (profile, offer) pair and explain it | LightGBM lambdarank over 14 features: BGE-M3 cosines, sparse, BM25, cross-encoder, skill coverage, level | First evaluation: cosine, BM25, cross-encoder, feature ablations. Model benchmark: 7 learners (LightGBM settings, pointwise LightGBM, HistGB, random forest, ridge, logistic, pairwise logistic) | LightGBM lambdarank (none of the alternatives is significantly better) | NDCG@10 0.844 vs 0.822 for cosine (+2.7 %, target +20 %) | `reports/a3.md`, `reports/bench_a3.md` |
| **A4 Application** | Profile + offer → summary, bullets, cover letter | RAG over CV blocks, JSON with sources (Qwen 2.5 7B), NLI verifier (mDeBERTa XNLI + qualifier rule), one rewrite, then removal | Generation: 4 conditions (whole CV, A1 digest, RAG free text, RAG + schema). Verifier: NLI, NLI + rule, BGE-M3 cosine, bge-reranker, 3 LLM judges. Generator: Qwen 2.5 7B, Llama 3.1 8B, Llama 3.2 3B (blind grading) | RAG + schema + NLI + rule, with Qwen 2.5 | Unsupported sentences 34.2 % (baseline) → **8.5 %** (target ≤ 2 %) | `reports/a4.md`, `reports/bench_verifier.md`, `reports/bench_choices.md` |
| **A6 Offer writer** | Brief (with an optional free-text description) → offer; rewrite of agentic (masculine-coded) wording | Lexicon of gender-coded terms, LLM rewrite of flagged sentences, NLI meaning check, skill-recall guard | LLM: Qwen 2.5 7B vs Llama 3.1 8B vs Llama 3.2 3B, on rewrite and drafting | Qwen 2.5 (56 % of rewrites accepted vs 24 %; 98 % of brief facts vs 60–63 %) | Agentic density −47 % (target −50 %), skill recall 100 % | `reports/a6.md`, `reports/bench_choices.md` |
| **A7 Screening** | Rank the applicants to an offer, with explanations and verified summaries | The A3 engine, A4-style verified summaries | A7 vs dense cosine, BM25, cross-encoder, required-skill coverage | A3 LightGBM (frozen) | Spearman ρ 0.33 (target ≥ 0.6), above cosine (0.27, not significant) | `reports/a7.md` |
| **A8 Fairness** | Counterfactual bias audit of the A7 chain | 180 perturbed CVs (first names, career gaps), exposure and four-fifths ratios | Mitigations: blind masking vs exposure re-ranking, with their NDCG cost | Masking | Career-gap score gap −99 % (target −50 %); no first-name bias found | `reports/a8.md` |

**Model benchmark (2026-12-05).** The benchmark compared every local model available for every role,
using dev data only. Its decision rule was fixed in advance: a component changes only if its gain has a
95 % confidence interval that excludes zero. Only A2 met the rule, and a fresh sealed test of 24 new
synthetic profiles confirmed the change. The frozen choices are in `reports/bench_choices.md`, the
fresh result in `reports/bench_fresh.md`, and the scripts in `scripts/bench_*.py`.

## Human check of the gold labels

To put a human in the loop, a person annotates a random sample of the test labels blind on the
**Annotation** page (`/annotation`, link "Contrôle humain" on the entry page), using the same guides.
The sample (`scripts/annot_sample.py`, seed 2026) has 250 items:

| Task | Items | Question |
|---|---|---|
| A4 | 100 sentences (stratified: 65 S, 33 U/C, 2 F; reweighted in the report) | Is every fact about the candidate in the CV? (S / U / C / F) |
| A3 / A7 | 60 candidate–offer pairs | Fit, graded 0–3 |
| A2 | 50 offers | Domains (0 / 1 / 2) and level |
| A6 | 40 drafted offer lines | Does the line add a fact that is not in the brief? |

How it works:
- **Blind:** Claude's labels stay hidden until a task is finished.
- **Adjudication:** the annotator then sees each disagreement and picks the final label. The blind answer
  is kept as well.
- **Several annotators:** each one has their own file in `data/annotation/answers/`, which stays out of git.
- **Report:** `scripts/annot_agreement.py <annotator> [annotator2]` writes `reports/human_check.md`, with
  Cohen's κ per task (quadratic-weighted for grades) and the A4 unsupported rate recomputed with the
  human-checked labels.
- **Data:** every CV in the sample is synthetic, of invented people.

## Application (FastAPI + React)

Every page but the entry and the project presentation needs an account. A candidate sees only their own
CVs, profiles and applications; a recruiter only their own offers and the applications sent to them; the
annotation page is for recruiters. Sign up from the app as a candidate or a recruiter. An admin account,
which sees everything, is created from the command line only:

```powershell
cd src; ..\.venv\Scripts\python -m service.auth create-admin you@example.org "Your Name"; cd ..
```

For a presentation, `$env:TALENTMATCH_DEMO = "1"` before starting the server adds two one-click demo
accounts (candidate, recruiter) to the sign-in page. It is off by default, since anyone who can reach the
app could then use it without a password.

The entry page lets you choose a space:
- **Candidat:** A1 profile → A2 offers → A3 fit → A4 verified application. Offers published by
  TalentMatch recruiters appear under **Offres TalentMatch**: the verified application can be **sent** to
  the recruiter. When the NLI check removes every summary sentence, A4 adds a factual one built from the
  A1 profile (latest job, offer skills found in the CV), checked by the same NLI. The letter opens with a
  subject line naming the offer; its first paragraph must tie a mission or skill of the offer to a CV fact
  (free motivation that the CV cannot back was removed by the NLI check, which left letters generic), and
  a letter left with fewer than 2 sentences gets first-person factual ones, NLI-checked. Offers imported from
  outside sources appear under **Autres sources** (see below).
- **Recruteur:** A6 inclusive offer → A7 explained ranking. A6 drafts from a short brief (title,
  contract, city, work mode, level, up to 5 skills). The recruiter can also write the whole offer, or
  notes, in the optional **Description** field (up to 6000 characters): A6 keeps every fact from it
  (missions, requirements, tools, pay, benefits), adds none, lays it out as hook, missions, profile and
  conditions, then rewrites the gender-coded sentences. A proposal that still holds a term of the same
  register gets one retry, and an ESCO skill made of the coded words themselves ("travailler de manière
  autonome") no longer counts as a lost skill. A refused proposal can still be kept with **Accepter quand
  même**: the recruiter decides, and the counter says how many were kept that way. In French drafts,
  an adjective left masculine right after « vous êtes / vous serez » gets the inclusive ending by rule
  (« prêt·e », « curieux·se »). With the field empty the prompt is the one scored
  on the A6 test; with a description, the result has not been benchmarked. A drafted offer can be
  **published**; the A7 ranking then covers the applications received, with or without the 60 demo
  applicants, and a **blind** mode ranks and summarizes the masked profiles (name, contact details and
  leave lines removed before A1, as in A8) and hides the names. Each A7 summary has 2 to 3 sentences in CV style: a pronoun subject
  ("il", "elle", "je", "le candidat") is removed by rule before the NLI check, an unsupported sentence is
  rewritten once from the CV, and when none survives, the summary falls back to factual sentences from the
  A1 profile, checked by the same NLI (dev only: 16 pairs, empty summaries 2 → 0, 2-3 kept sentences 7 → 14).
- **Équité:** A8 live counterfactual test and audit results. **Les six variantes d'un coup** audits one
  applicant, at any rank, on all six variants in one job. A1 now removes a leave heading ("Congé
  parental", sabbatical) before reading the CV, so it cannot shift the skills read nearby; on the dev
  audit (10 CVs × 4 offers, ranks 1 to 59), G2 and G3 now give the same profile as G1 for 10 of 10 CVs
  (was 8), and the 60 applicants' profiles are unchanged.

**Outside offer sources.** The 600-offer corpus is a frozen snapshot that every evaluation used; it is
never changed. Other offers are imported by hand into a separate `live_offers` table (ids `live-…`,
expired after 60 days), and candidates search them under **Autres sources**: BGE-M3 keeps the closest,
then A3 scores them. To apply, the candidate follows the offer's link. Since 2026-12-08 they are also
fetched live from freehire.me (free, no key), from the app ("Actualiser maintenant", or every day) or with
`refresh`; details in [docs/CHANGES-2026-12-08-adam.md](docs/CHANGES-2026-12-08-adam.md).

```powershell
cd src
..\.venv\Scripts\python -m service.sources apify export.json                  # Apify LinkedIn dataset export
..\.venv\Scripts\python -m service.sources folder D:\livre_pfe --company "X"  # one PDF/DOCX/TXT per PFE subject
..\.venv\Scripts\python -m service.sources france-travail "data scientist"    # needs FT_CLIENT_ID, FT_CLIENT_SECRET
..\.venv\Scripts\python -m service.sources freehire "data scientist"          # freehire.me, Tunisia + France + remote
..\.venv\Scripts\python -m service.sources refresh                            # 18 searches, drop stale, encode
..\.venv\Scripts\python -m service.sources list
cd ..
```

Apify runs are paid: run the LinkedIn jobs actor on apify.com and import its JSON export. France Travail
needs a free application on francetravail.io (API "Offres d'emploi v2"); its keys are read from the
environment only, and only the keywords are sent.

Design and trade-offs are in `docs/architecture-app.md`.

```powershell
.venv\Scripts\python -m pip install -e ".[dev,ner,link,offres,ui]"
cd frontend; npm install; npm run build; cd ..          # once: builds frontend\dist
ollama serve                                            # other terminal; model qwen2.5:latest
.venv\Scripts\uvicorn service.api:app --app-dir src --port 8000
```

Open http://localhost:8000 (API docs: /api/docs). For front-end work, `npm run dev` in `frontend/` serves
on :5173 with `/api` proxied to :8000.

- **State:** one SQLite file, `data/app/talentmatch.db` (gitignored, like all of `data/`): accounts,
  CVs, profiles, offers, applications and cached rankings. The session signing key is created once in
  `data/app/secret.key`.
- **Personal data:** a CV is uploaded only with an explicit consent checkbox (the date is stored), kept
  in `data/app/cvs/` (never served by the web server) for 180 days at most, then purged with its profile
  and applications by a daily job. **Mes données** lists what is held and deletes the data, or the
  whole account, at once. CV text is never written to the logs, and nothing leaves the machine.
- **Demo CVs:** the 60 synthetic applicants of A7 (invented people).
- **GPU sharing:** the 6 GB GPU holds either the PyTorch models or the LLM. `src/service/engine.py`
  swaps them between steps, and one worker runs the GPU jobs in turn.
- **A2 queries:** encoded on the CPU. The chunk vectors of the offers are computed once and cached
  next to the corpus.
- **Fallback:** the earlier Streamlit version still works:
  `.venv\Scripts\streamlit run app\streamlit_app.py`.

## Setup (Windows)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu121
.venv\Scripts\python -m pip install -e ".[dev,ner,link,offres,ui]"
.venv\Scripts\python -m pytest
```

Local models:
- **Ollama:** `qwen2.5:latest`.
- **Hugging Face:** BGE-M3, bge-reranker-v2-m3 and mDeBERTa-v3 XNLI.
- **Project models:** the trained models (CRF, NER `ner_mdeberta`, ESCO encoder `e5_esco`, A3 LightGBM)
  and the ESCO files live in `data/`, which is not in git. Their hashes are in `reports/frozen_models.md`.

**On another PC.** A clone has the code but not `data/`. On the PC that has it,
`scripts/pack_runtime.py` writes the run-time files into zips of under 1.9 GB (about 3 GB in all):
the project models, ESCO, the public offers and the synthetic demo CVs, with no real CV. On the new
PC, unzip every part at the root of the clone, then run `scripts/fetch_public_models.py`, which
downloads the three public models (BGE-M3, bge-reranker-v2-m3, mDeBERTa XNLI; about 5 GB) at the
pinned revisions. `--full` makes one zip that also holds those models. The steps are in
`LISEZMOI_PACK.txt` inside each zip.

## Profile a CV from the command line (A1)

```powershell
.venv\Scripts\python scripts\profile_cv.py cv.pdf [more.docx ...] [--date 2026-12-01] [--out data\profiles_out]
    [--store data\runs]   # also write each stage's output: data\runs\<sha256>\stage1.json ... stage5.json
    [--github]            # enrich with the public GitHub API: sends the CV's GitHub login to api.github.com
```

```python
from profileur.pipeline import profile_cv
profile = profile_cv("cv.pdf")          # raises ProfileError for an out-of-scope or empty file
```

A1 handles single-column CVs, as native PDF or DOCX, in French or English. It is deterministic (it
records the file's SHA-256), never invents a field and never rephrases the CV. Two-column and scanned
CVs are rejected with an explicit status (`unsupported_two_columns`, `unsupported_scanned`).

## Repository layout

| Path | Content |
|---|---|
| `src/profileur/` | A1: extraction, sections, entities, ESCO / ISCO linking, profile |
| `src/offres/` | A2: corpus import, BM25, dense e5-esco and BGE-M3 indexes, level rerank, LangGraph agent; A3 features |
| `src/candidature/` | A4: generation, NLI verifier |
| `src/service/`, `frontend/` | FastAPI back end and React front end |
| `scripts/` | Data building, training, evaluation (`a2_*` … `a8_*`, `eval_*`) and benchmark (`bench_*`) scripts |
| `docs/` | Annotation guides and test protocols, written before each test; app architecture |
| `reports/` | Results per agent and per benchmark |
| `splits/` | Dev / test splits |

## Data and privacy

CVs are personal data: `data/` is gitignored, and no CV or report quoting a real CV is ever committed.
Real CVs are split by person (`splits/real.json`). Every other CV in the project is synthetic, of
invented people. The job offers are public LinkedIn offers, with contact details masked. GPU training
ran on Kaggle, using public ESCO data and synthetic CVs only.
