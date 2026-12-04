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
- **Privacy**: an uploaded CV never touches the disk beyond a temporary folder deleted at once; profiles
  live in memory only, with a 2-hour expiry; the server listens on localhost only.
- **One launch command** on a prepared machine; `docker compose up` stays a later step (section 6).
- **Hardware**: one RTX 4050, 6 GB. The PyTorch models (A1 NER + ESCO encoder, BGE-M3, reranker, NLI) and
  the LLM (Qwen 2.5 7B in Ollama, ~4.7 GB) cannot sit on it together.
- **Latency** (measured, end-to-end test 2026-12-04): A1 35 s cold, then ~5 s; search < 1 s; scoring of
  5 offers 22 s; ranking 60 applicants 29 s; A4 application ~120-180 s; A6 draft ~50 s; A8 comparison 10-20 s.
- **Users**: one presenter at a time (a defence demo), a handful at most.

## 2. High-level design

```
 Browser ── React SPA (Vite, TypeScript, Tailwind) ─────────────────────────────┐
   /  /candidat  /recruteur  /equite                                            │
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
| `POST /api/rankings` | `{offer_id}` or `{offer: {title, text, …}}` | job → 60 ranked applicants | queued |
| `POST /api/summaries` | `{qid, offer_id \| offer}` | job → verified summary | queued |
| `POST /api/audit/counterfactual` | `{qid, variant, blind, offer_id}` | job → Δ score, ranks, both queries | queued |
| `GET /api/audit/results` | | the A8 test tables (reports/a8.md) | sync |
| `GET /api/jobs/{id}` | | `{status, log[], result, error}` | sync |

Queued endpoints answer `202 {job_id}` at once. A job is `queued → running → done | error`; its log
lines are the step messages the agents already print ("Vérification de chaque phrase …").

### Data model and storage

No database in this version: everything the demo shows is computed from files that are already
versioned or gitignored (`data/`). In memory: `profiles[profile_id]` (CandidateProfile + student flag +
CV language), `jobs[job_id]`, `rankings[offer_key]` (reused by A8 for ranks). Both expire after 2 hours.
The spec's PostgreSQL schema (profiles, offers, applications, rankings, audit_log) is the next step when
the app must remember users between sessions (section 6).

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
| Storage | in memory | PostgreSQL (spec 8.4) | No account or history is needed in a demo; privacy is simpler when nothing is stored |
| Serving | FastAPI serves the built SPA | separate Node server | One process, one port, works offline |
| Engine | `src/service/engine.py`, framework-free | keep it in the Streamlit app | Both interfaces share one tested path to the agents |

## 6. What to revisit as the system grows

1. **PostgreSQL** as the source of truth (spec schema), with consent and 90-day purge, once users log in.
2. **Docker Compose** (API + Ollama + built front end) for the spec's `docker compose up` criterion.
3. **Streaming** of LLM tokens (SSE) if A4's 2-3 minutes feel long in the demo.
4. **A real queue** (Redis/RQ) and one worker per GPU if more than one user must be served.
5. **Auth and roles** (candidate / recruiter) before any deployment beyond localhost.
