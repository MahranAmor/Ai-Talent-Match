# TalentMatch AI: application architecture (FastAPI + React)

Written 2026-12-04, when the demo interface moved from Streamlit to a FastAPI back end and a React
front end (the user's choice: "a professional interface"). The agents are unchanged: the back end
calls them exactly as they were evaluated (reports/a1 … a8).

## 1. Requirements

**Functional**

| Journey | Steps | Agents |
|---|---|---|
| Candidate | upload a CV (or pick a demo CV) → profile → matching offers with filters → fit score and skill gaps → verified application | A1, A2, A3, A4 |
| Recruiter | brief → inclusive offer (or rewrite of an existing one) → ranking of the 60 demo applicants with explanations → verified summaries | A6, A7 |
| Fairness | one CV, one changed attribute (first name, career gap) → score and rank gap, with or without the blind mask; audit results | A8 |

**Non-functional**

- **Offline and local** (spec 11.2: the demo runs without a connection): no CDN, no web fonts, no external
  API; the built front end is served by the back end.
- **Privacy** (revised 2026-12-08, section 7): an uploaded CV is kept only with consent, 180 days at most,
  outside the folder the web server serves; every user can delete their data or account at once; the
  server listens on localhost only.
- **One launch command** on a prepared machine; `docker compose up` stays a later step (section 6).
- **Hardware**: one RTX 4050, 6 GB. The PyTorch models (A1 NER + ESCO encoder, BGE-M3, reranker, NLI) and
  the LLM (Qwen 2.5 7B in Ollama, ~4.7 GB) cannot sit on it together.
- **Latency** (measured, end-to-end test 2026-12-04): A1 35 s cold, then ~5 s; search < 1 s; scoring of
  5 offers 22 s; ranking 60 applicants 29 s; A4 application ~120-180 s; A6 draft ~50 s; A8 comparison 10-20 s.
- **Users**: one presenter at a time (a defence demo), a handful at most.

## 2. High-level design

```
 Browser ── React SPA (Vite, TypeScript, Tailwind) ─────────────────────────────┐
   / (choose a space)  /candidat  /recruteur/{offre,tri,equite}  /presentation  │
   polls GET /api/jobs/{id} every second while a job runs                       │
                                                                                 ▼
 FastAPI (uvicorn, localhost:8000) ── serves /api/* and the built SPA (frontend/dist)
   │  fast, synchronous: health, demo lists, offers, search (A2), audit results
   │  slow, queued:      profile (A1), score (A3), application (A4), draft/rewrite (A6),
   │                     ranking + summaries (A7), counterfactual (A8)
   ▼
 JobQueue: ONE worker thread, FIFO ── the GPU is the bottleneck, so jobs never run in parallel
   ▼
 service.engine (src/service/engine.py) ── the agents, cached models, GPU swap
   ├─ PyTorch on GPU: A1 Profiler, BGE-M3, bge-reranker-v2-m3, mDeBERTa NLI
   ├─ Ollama (localhost:11434): qwen2.5 for A4, A6, A7 summaries
   └─ files: offer corpus (600 offers), ESCO, frozen LightGBM models, synthetic demo CVs
```

The Streamlit app (`app/`) stays as a fallback and calls the same `service.engine`.

## 3. Deep dive

### API contract

| Method and path | Body / query | Returns | Kind |
|---|---|---|---|
| `GET /api/health` | | `{gpu, ollama, queue}` | sync |
| `GET /api/demo/applicants` | | the 60 synthetic applicants (qid, name, domain, level, student) | sync |
| `GET /api/offers/a7` | | the 16 A7 offers (id, title, company, …) | sync |
| `GET /api/offers/{id}` | | one offer with its text | sync |
| `POST /api/profiles` | multipart `file` + `student`, or JSON `{qid}` | job → `{profile_id, profile}` | queued |
| `POST /api/search` | `{profile_id, countries, contracts, remote, k}` | ranked offers (A2) | sync |
| `POST /api/score` | `{profile_id, offer_ids}` | job → scored offers with percentile, gaps, signals | queued |
| `POST /api/applications` | `{profile_id, offer_id}` | job → units with verification status, text | queued |
| `POST /api/offers/draft` | brief | job → draft, rewrite items, facts, density | queued |
| `POST /api/offers/rewrite` | `{text, lang}` | job → rewrite items, density | queued |
| `POST /api/offers/{id}/accept` | `{original, proposal}` | keeps a refused A6 proposal in the saved offer, new density | sync |
| `POST /api/rankings` | `{offer_id}` or `{offer: {title, text, …}}` | job → 60 ranked applicants | queued |
| `POST /api/summaries` | `{qid, offer_id \| offer}` | job → verified summary | queued |
| `POST /api/audit/counterfactual` | `{qid, variant, blind, offer_id}` | job → Δ score, ranks, both queries | queued |
| `POST /api/audit/sweep` | `{qid, blind, offer_id}` | job → the six variants on one applicant: Δ, rank, months | queued |
| `GET /api/audit/results` | | the A8 test tables (reports/a8.md) | sync |
| `GET /api/jobs/{id}` | | `{status, log[], result, error}` | sync |
| `POST /api/auth/{register,login,logout}`, `GET /api/auth/me` | `{email, password, name, role}` | the user (session cookie) | sync |
| `GET`, `DELETE /api/me/data` | `?account=true` | what is held / counts deleted | sync |
| `GET /api/profiles`, `GET`, `DELETE /api/profiles/{id}` | | the user's profiles | sync |
| `GET /api/offers/published`, `GET /api/offers/mine` | | TalentMatch offers | sync |
| `GET /api/live/offers`, `POST /api/live/search` | `{profile_id, k}` | imported outside offers: counts; BGE-M3 pre-selection (then `/api/score`) | sync |
| `POST /api/offers/{id}/publish`, `DELETE /api/offers/{id}` | `{published}` | the offer | sync |
| `POST /api/applications/{id}/send`, `GET`, `DELETE /api/applications/{id}` | | the application | sync |
| `GET /api/recruiter/applications` | | applications sent to the recruiter's offers | sync |

Since 2026-12-08 `POST /api/rankings` takes `{offer_id, demo, blind}` and `POST /api/summaries`
`{offer_id, qid | application_id, blind}`; every endpoint except health and `/api/auth/*` needs a session
(section 7).

Queued endpoints answer `202 {job_id}` at once. A job is `queued → running → done | error`; its log
lines are the step messages the agents already print ("Vérification de chaque phrase …").

### Data model and storage

Until 2026-12-08 nothing was stored: profiles and rankings lived in memory for 2 hours. Section 7
describes the SQLite store that replaced it. Jobs (`jobs[job_id]`) stay in memory, 2-hour expiry,
readable by their owner only.

### Caching

- Models: one instance each (`functools.lru_cache`), dropped from the GPU before an LLM step.
- Rankings per offer: computed once per server run (the 60 applicants do not change).
- Semantic features are not cached across offers: the 60-applicant ranking costs ~30 s once.

### Errors

- A CV out of A1's scope (two columns, scanned) → the job fails with A1's own message, shown as is.
- Ollama down → `/api/health` says so; LLM buttons are disabled with the fix (`ollama serve`).
- No GPU → the engine stops with the RTX 4050 recovery note (`offres.encode.gpu_or_fail`), never a silent
  CPU fallback (minutes would become hours).
- LLM output that does not parse → the agents' own fallbacks (empty unit list, A4 schema mode).

## 4. Scale and reliability

The system is sized for one presenter. The single worker is deliberate: two jobs on a 6 GB GPU would
evict each other's models or overflow the memory. Throughput is roughly one A4 application per 2-3
minutes. Scaling out would mean one worker per GPU behind a real queue (Redis/RQ or Celery); nothing
in the API contract changes, since clients already poll jobs.

## 5. Trade-offs

| Decision | Chosen | Alternative | Why |
|---|---|---|---|
| Front end | React + Vite + Tailwind | Streamlit (spec default) | Product-grade look and routing; Streamlit kept as fallback. Cost: Node in the build, a second language |
| Long tasks | job + polling | WebSocket / SSE streaming | Polling is trivial to debug and survives reloads; 1 s latency is irrelevant next to 30-180 s jobs |
| Concurrency | 1 worker thread | process pool | The GPU is the shared resource; threads share the loaded models |
| Storage | SQLite, one file (from 2026-12-08) | PostgreSQL (spec 8.4) | Accounts and applications must survive a restart; one local file, no server to run, same tables as the spec |
| Serving | FastAPI serves the built SPA | separate Node server | One process, one port, works offline |
| Engine | `src/service/engine.py`, framework-free | keep it in the Streamlit app | Both interfaces share one tested path to the agents |

## 6. What to revisit as the system grows

1. **PostgreSQL** instead of SQLite if several workers or machines must share the state (the tables map 1:1).
2. **Docker Compose** (API + Ollama + built front end) for the spec's `docker compose up` criterion.
3. **Streaming** of LLM tokens (SSE) if A4's 2-3 minutes feel long in the demo.
4. **A real queue** (Redis/RQ) and one worker per GPU if more than one user must be served.
5. **HTTPS** (`https_only` session cookie) and a CSRF token before any deployment beyond localhost; the
   `same_site=lax` cookie covers cross-site form posts on localhost only.

## 7. Accounts, storage and personal data (2026-12-08)

Added after the recruiter-side review of 2026-12-08 (docs/review-2026-12-08-adam.md).

**Roles.** `candidate`, `recruiter` (self-service sign-up) and `admin` (command line only:
`python -m service.auth create-admin`). Each endpoint declares the roles it accepts
(`Depends(require(...))`). Ownership is checked on every row: a candidate reads only their profiles and
applications, a recruiter only their offers and the applications *sent* to them, the admin everything.
A queued job is readable by its owner only. An unknown id and someone else's id give the same 404.

**Sessions.** Passwords are hashed with scrypt (n=2^14, r=8, p=1, 16-byte random salt, standard library).
The session is Starlette's signed cookie `tm_session` (HttpOnly, `same_site=lax`, 8 hours) holding the
user id only; the key is generated once in `data/app/secret.key`. Five failed logins for an address
lock it for 10 minutes. Optional one-click demo accounts for a presentation: `TALENTMATCH_DEMO=1`, off by
default.

**Store** (`src/service/store.py`, `data/app/talentmatch.db`):

| Table | Holds | Deleted with |
|---|---|---|
| users | email, name, role, scrypt hash | "delete my account" |
| cvs | file path in `data/app/cvs/`, SHA-256, upload and consent dates | delete data/account, 180-day purge |
| profiles | A1 profile JSON, its blind version (A8 mask then A1), source (upload or demo) | idem |
| offers | TalentMatch offers (`tm-…`), brief, published flag | the recruiter's deletion |
| applications | A4 result JSON, status draft or sent | the candidate's deletion, purge, offer deletion |
| rankings | cached A7 ranking per (offer, demo applicants, blind) | any change to the pool |

The frozen evaluation data (offer corpus, demo applicants, gold labels) stays in files.

**Apply flow.** A recruiter publishes a drafted offer; candidates see it under "Offres TalentMatch",
score it with A3, generate the A4 application and send it. The recruiter ranks the received applications,
optionally with the 60 demo applicants, and reads each one.

**Blind mode.** The A8 mask (name, contact lines, leave lines) is applied to the extracted text, then A1
runs on it; ranking and A7 summaries use that profile and the names are replaced by the rank. For an
uploaded CV both versions are computed at upload; for the 60 demo applicants on first use, then kept in
`data/app/masked_demo/`.

**Personal data.** Explicit consent checkbox before an upload (date stored); 180-day retention, purged
daily by the server; "Mes données" lists what is held and deletes the data or the account; CV files are
outside the served folder; no CV text in the logs; nothing leaves the machine.
