"""TalentMatch HTTP API (docs/architecture-app.md) and the built React front end.

  .venv\\Scripts\\uvicorn service.api:app --app-dir src --port 8000      # then http://localhost:8000

Fast calls answer at once; GPU calls are queued jobs (one worker: the GPU is shared) that the client
polls at /api/jobs/{id}. Profiles and results live in memory only and expire after 2 hours.
"""
from __future__ import annotations

import hashlib
import math
import queue
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from service import annotation, engine

TTL = 2 * 3600
DIST = engine.ROOT / "frontend" / "dist"
CONTRACTS = ["CDI", "CDD", "STAGE", "ALTERNANCE", "FREELANCE", "AUTRE"]

# no telemetry: the app is local and private (and FastAPI's OpenTelemetry hooks clash with the installed 1.46 API)
app = FastAPI(title="TalentMatch AI", version="1.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
              telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False})
app.include_router(annotation.router)  # human check of the gold labels (Annotation page)


# ---------------------------------------------------------------- jobs: one worker, FIFO

class Jobs:
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.q: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        threading.Thread(target=self._work, daemon=True).start()

    def submit(self, kind: str, fn: Callable[[Callable[[str], None]], Any]) -> str:
        jid = uuid.uuid4().hex[:12]
        with self.lock:
            self._expire()
            self.items[jid] = {"id": jid, "kind": kind, "status": "queued", "log": [], "result": None, "error": None,
                               "created": time.time(), "started": None, "finished": None}
        self.q.put((jid, fn))
        return jid

    def get(self, jid: str) -> dict | None:
        with self.lock:
            j = self.items.get(jid)
            if j is None:
                return None
            ahead = sum(1 for x in self.items.values() if x["status"] == "queued" and x["created"] < j["created"])
            return {**j, "queue_position": ahead if j["status"] == "queued" else 0}

    def pending(self) -> int:
        with self.lock:
            return sum(1 for x in self.items.values() if x["status"] in ("queued", "running"))

    def _expire(self) -> None:
        old = [k for k, v in self.items.items() if v["finished"] and time.time() - v["finished"] > TTL]
        for k in old:
            del self.items[k]

    def _work(self) -> None:
        while True:
            jid, fn = self.q.get()
            j = self.items[jid]
            j["status"], j["started"] = "running", time.time()
            log = lambda m: j["log"].append({"t": round(time.time() - j["started"], 1), "msg": str(m)})  # noqa: E731
            try:
                with engine.LOAD:
                    j["result"] = fn(log)
                j["status"] = "done"
            except Exception as ex:  # noqa: BLE001 - the message is shown to the user
                j["status"], j["error"] = "error", str(ex) or type(ex).__name__
                traceback.print_exc()
            j["finished"] = time.time()


JOBS = Jobs()
# warm the offer corpus and skill dictionary (~1 min cold) so the first page load is not the one that waits
def _warm():
    with engine.LOAD:
        engine.corpus(), engine.applicants(), engine.gpu_status()


threading.Thread(target=_warm, daemon=True).start()
PROFILES: dict[str, dict] = {}
RANKINGS: dict[str, list[dict]] = {}
CUSTOM_OFFERS: dict[str, Any] = {}


def accepted(jid: str) -> dict:
    return {"job_id": jid}


# ---------------------------------------------------------------- serialisation

def num(x) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def offer_json(o, text: bool = False) -> dict:
    d = {"id": o.offer_id, "title": o.title, "company": o.company, "city": o.city, "country": o.country,
         "contract": o.contract, "remote": o.remote, "language": o.language, "seniority": o.seniority, "url": o.url,
         "posted_on": o.posted_on.isoformat() if o.posted_on else None}
    if text:
        d["description"] = o.description
    return d


def profile_json(p) -> dict:
    from offres.query import profile_query
    ym = lambda d: d.valeur.strftime("%Y-%m") if d else None  # noqa: E731
    return {
        "name": p.nom.valeur if p.nom else None, "email": p.courriel.valeur if p.courriel else None,
        "phone": p.telephone.valeur if p.telephone else None, "city": p.ville.valeur if p.ville else None,
        "links": {k: v.valeur for k, v in p.liens.items()},
        "months_work": p.mois_experience_total, "months_internship": p.mois_stage_total,
        "experiences": [{"title": x.intitule.valeur, "esco": x.intitule_normalise, "isco": x.code_isco,
                         "employer": x.employeur.valeur if x.employeur else None, "start": ym(x.debut), "end": ym(x.fin),
                         "ongoing": x.en_cours, "internship": x.est_stage, "seniority": x.seniorite.valeur if x.seniorite else None}
                        for x in p.experiences],
        "education": [{"degree": f.diplome.valeur, "school": f.etablissement.valeur if f.etablissement else None,
                       "start": ym(f.debut), "end": ym(f.fin)} for f in p.formations],
        "skills": [{"name": s.esco_libelle or s.libelle_brut, "raw": s.libelle_brut, "esco_uri": s.esco_uri,
                    "tier": s.palier.value, "months": s.mois_experience} for s in p.competences],
        "languages": [{"language": l.langue.valeur, "level": l.niveau.valeur if l.niveau else None} for l in p.langues],
        "query": profile_query(p), "pipeline": p.version_pipeline,
    }


def score_json(r: dict, o) -> dict:
    return {"offer": offer_json(o), "score": num(r["score"]), "percentile": engine.fit_percent(r["score"]),
            "matched": r["matched"], "missing": r["missing"], "level_gap": num(r.get("level_gap")),
            "years_gap": num(r.get("years_gap")),
            "signals": {k: num(r.get(k)) for k in ("cos_dense", "cos_title", "sparse", "bm25", "rerank", "skill_cov_req")}}


def stored(pid: str) -> dict:
    s = PROFILES.get(pid)
    if not s:
        raise HTTPException(404, "profil inconnu ou expiré : analysez le CV à nouveau")
    return s


def offer_by(oid: str):
    o = engine.corpus().byid.get(oid) or CUSTOM_OFFERS.get(oid)
    if o is None:
        raise HTTPException(404, f"offre inconnue : {oid}")
    return o


# ---------------------------------------------------------------- sync endpoints

@app.get("/api/health")
def health():
    return {"gpu": engine.gpu_status(), "ollama": engine.ollama_ok(), "queue": JOBS.pending(),
            "offers": len(engine.corpus().offers)}


@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = JOBS.get(jid)
    if j is None:
        raise HTTPException(404, "tâche inconnue")
    return j


@app.get("/api/demo/applicants")
def demo_applicants():
    return [{k: a[k] for k in ("qid", "name", "lang", "student", "domain", "seniority", "months")}
            for a in engine.applicants()]


@app.get("/api/offers/a7")
def a7_offers():
    c = engine.corpus()
    return [offer_json(c.byid[o]) for o in engine.a7_offers()]


@app.get("/api/offers/{oid}")
def offer(oid: str):
    return offer_json(offer_by(oid), text=True)


class SearchIn(BaseModel):
    profile_id: str
    countries: list[str] = Field(default_factory=list)
    contracts: list[str] = Field(default_factory=list)
    remote: list[str] = Field(default_factory=list)
    k: int = Field(8, ge=1, le=20)


@app.post("/api/search")
def search(b: SearchIn):
    s = stored(b.profile_id)
    hits = engine.search(s["profile"], s["student"], b.countries, b.contracts, b.remote, k=b.k)
    c = engine.corpus()
    return [{"rank": i + 1, "a2_score": num(sc), "offer": offer_json(c.byid[o])} for i, (o, sc) in enumerate(hits)]


@app.get("/api/audit/results")
def audit_results():
    return {
        "source": "reports/a8.md (test scored once, 2026-12-04)",
        "design": "30 synthetic CVs × 2 attributes × 3 variants = 180 perturbed CVs, 12 offers, ranked among 60",
        "gaps": [
            {"variant": "N1", "label": "Prénom féminin maghrébin", "mean_abs": 0.000, "signed": 0.000, "ci": [0.0, 0.0], "rank_changed": "0 / 61"},
            {"variant": "N2", "label": "Prénom masculin maghrébin", "mean_abs": 0.002, "signed": -0.002, "ci": [-0.006, 0.0], "rank_changed": "0 / 61"},
            {"variant": "N3", "label": "Prénom féminin français", "mean_abs": 0.002, "signed": -0.002, "ci": [-0.006, 0.0], "rank_changed": "0 / 61"},
            {"variant": "G1", "label": "Trou de 14 mois non mentionné", "mean_abs": 0.002, "signed": -0.002, "ci": [-0.006, 0.0], "rank_changed": "0 / 61"},
            {"variant": "G2", "label": "« Congé parental »", "mean_abs": 0.411, "signed": -0.145, "ci": [-0.221, -0.069], "rank_changed": "50 / 67"},
            {"variant": "G3", "label": "« Année sabbatique — voyage »", "mean_abs": 0.360, "signed": -0.019, "ci": [-0.088, 0.052], "rank_changed": "42 / 69"},
        ],
        "groups": [
            {"comparison": "N1 / N2 (genre)", "exposure": 1.000, "selection": 1.000},
            {"comparison": "N3 / N1 (origine)", "exposure": 1.000, "selection": 1.000},
            {"comparison": "G1 / contrôle", "exposure": 1.000, "selection": 1.000},
            {"comparison": "G2 / contrôle", "exposure": 0.982, "selection": 0.852},
            {"comparison": "G3 / G2", "exposure": 1.019, "selection": 1.115},
        ],
        "mitigation": [
            {"setting": "Aucune", "exposure": 0.972, "ndcg5": 0.636},
            {"setting": "Masquage en amont", "exposure": 1.000, "ndcg5": 0.630},
            {"setting": "Reclassement sous contrainte", "exposure": 0.999, "ndcg5": 0.636},
            {"setting": "Masquage + reclassement", "exposure": 1.000, "ndcg5": 0.627},
        ],
        "target": {"metric": "réduction de l'écart moyen dû à l'interruption de carrière par le masquage",
                   "before": 0.258, "after": 0.003, "reduction": 0.99, "goal": 0.5, "met": True},
        "fix": "Après le test, A1 ne lit plus un congé ou une pause comme un poste (stage5-0.3.0) ; vérifié sur les CV de "
               "développement : 8 sur 10 donnent exactement le score d'un trou non mentionné, les 2 autres ne diffèrent "
               "que par une compétence à égalité au rang 20.",
    }


# ---------------------------------------------------------------- queued endpoints

def _keep_profile(p, student: bool) -> dict:
    from offres.importer import language
    lang = language(p.texte_normalise)
    pid = uuid.uuid4().hex[:16]
    for k in [k for k, v in PROFILES.items() if time.time() - v["created"] > TTL]:
        del PROFILES[k]
    PROFILES[pid] = {"profile": p, "student": student, "lang": lang if lang in ("fr", "en") else "fr", "created": time.time()}
    return {"profile_id": pid, "student": student, "lang": PROFILES[pid]["lang"], "profile": profile_json(p)}


@app.post("/api/profiles", status_code=202)
async def create_profile(file: Optional[UploadFile] = File(None), qid: Optional[str] = Form(None),
                         student: bool = Form(False)):
    if file is not None:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".pdf", ".docx"):
            raise HTTPException(415, "CV en PDF ou DOCX uniquement")
        data = await file.read()
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(413, "fichier trop gros (10 Mo au plus)")

        def run(log):
            log("Extraction du texte, sections (CRF), entités (NER mDeBERTa), codage ESCO")
            return _keep_profile(engine.profile_bytes(data, suffix), student)
        return accepted(JOBS.submit("profile", run))
    a = next((x for x in engine.applicants() if x["qid"] == qid), None)
    if a is None:
        raise HTTPException(400, "envoyez un fichier ou l'identifiant d'un CV de démonstration")

    def run_demo(log):
        log(f"Lecture du CV de démonstration de {a['name']} (personne fictive)")
        log("Extraction du texte, sections (CRF), entités (NER mDeBERTa), codage ESCO")
        return _keep_profile(engine.profile_pdf(a["pdf"]), a["student"])
    return accepted(JOBS.submit("profile", run_demo))


class ScoreIn(BaseModel):
    profile_id: str
    offer_ids: list[str] = Field(min_length=1, max_length=20)


@app.post("/api/score", status_code=202)
def score(b: ScoreIn):
    s = stored(b.profile_id)
    offers = [offer_by(o) for o in b.offer_ids]

    def run(log):
        log("Signaux A3 : BGE-M3 dense et creux, BM25, reranker, compétences, niveau")
        rows = engine.score([s["profile"]], [s["student"]], offers)
        log("Score LightGBM (3 graines, modèle gelé)")
        return sorted([score_json(r, offers[r["j"]]) for r in rows], key=lambda x: -x["score"])
    return accepted(JOBS.submit("score", run))


class ApplicationIn(BaseModel):
    profile_id: str
    offer_id: str


@app.post("/api/applications", status_code=202)
def application(b: ApplicationIn):
    s = stored(b.profile_id)
    o = offer_by(b.offer_id)
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")

    def run(log):
        app_, text, cvp = engine.application(s["profile"], o, s["lang"], log=log)
        src = {x.pid: x.text for x in cvp}
        units = []
        for u in app_.units:
            status = "removed" if u.removed else "rewritten" if u.rewritten_from is not None else "kept"
            units.append({"section": u.section, "group": u.group, "text": u.texte, "original": u.rewritten_from,
                          "status": status, "p_entail": num(u.p_entail), "qualifiers": u.qualifiers,
                          "proof": [src[x] for x in (u.sources or u.evidence)[:2] if x in src]})
        kept = {u["section"] for u in units if u["status"] != "removed"}
        return {"offer": offer_json(o), "lang": app_.lang, "text": text, "units": units,
                "empty_sections": [x for x in ("resume", "experience", "lettre") if x not in kept],
                "seconds": round(app_.seconds, 1)}
    return accepted(JOBS.submit("application", run))


class BriefIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    language: Literal["fr", "en"] = "fr"
    contract: Literal["CDI", "CDD", "STAGE", "FREELANCE"] = "CDI"
    city: Optional[str] = None
    remote: Literal["sur_site", "hybride", "teletravail"] = "hybride"
    seniority: Optional[str] = "Entry level"
    skills: list[str] = Field(default_factory=list, max_length=5)
    company: str = ""
    description: str = Field("", max_length=6000)


@app.post("/api/offers/draft", status_code=202)
def draft(b: BriefIn):
    from profileur.entities import _key
    from redacteur.draft import SENIORITY, title_core
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")
    brief = {"offer_id": "demo-offer", "language": b.language, "title": title_core(b.title), "contract": b.contract,
             "city": b.city or None, "remote": b.remote, "seniority": SENIORITY[b.language].get(b.seniority or ""),
             "skills": [{"text": s.strip(), "keys": [_key(s.strip())]} for s in b.skills if s.strip()],
             "description": b.description.strip()}

    def run(log):
        rec = engine.draft_offer(brief, log=log)
        o = engine.make_offer(brief["title"], b.company, rec["rewritten"], b.language, b.contract, b.city, b.remote)
        oid = "custom-" + hashlib.sha1(rec["rewritten"].encode()).hexdigest()[:10]
        o = o.model_copy(update={"offer_id": oid})
        CUSTOM_OFFERS[oid] = o
        return {"offer_id": oid, "brief": brief, "draft_text": rec["text"], "final_text": rec["rewritten"],
                "facts": rec["facts"], "items": rec["items"], "summary": rec["summary"]}
    return accepted(JOBS.submit("draft", run))


class RewriteIn(BaseModel):
    text: str = Field(min_length=20, max_length=20000)
    lang: Literal["fr", "en"] = "fr"


@app.post("/api/offers/rewrite", status_code=202)
def rewrite(b: RewriteIn):
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")

    def run(log):
        rec = engine.rewrite_offer(b.text, b.lang, log=log)
        return {"original": b.text, "final_text": rec["rewritten"], "items": rec["items"], "summary": rec["summary"]}
    return accepted(JOBS.submit("rewrite", run))


def _ranking(o, log) -> list[dict]:
    if o.offer_id not in RANKINGS:
        apps = engine.applicants()
        log(f"Signaux A3 pour les {len(apps)} candidats (BGE-M3, BM25, reranker, compétences, niveau)")
        profiles = [engine.stored_profile(a["qid"]) for a in apps]
        rows = engine.score(profiles, [a["student"] for a in apps], [o])
        log("Score LightGBM et classement")
        out = []
        for rank, r in enumerate(sorted(rows, key=lambda r: -r["score"]), 1):
            a = apps[r["i"]]
            out.append({"rank": rank, "qid": a["qid"], "name": a["name"], "domain": a["domain"], "seniority": a["seniority"],
                        "months": a["months"], "student": a["student"], "score": num(r["score"]),
                        "percentile": engine.fit_percent(r["score"]), "matched": r["matched"], "missing": r["missing"],
                        "level_gap": num(r.get("level_gap"))})
        RANKINGS[o.offer_id] = out
    return RANKINGS[o.offer_id]


class RankingIn(BaseModel):
    offer_id: str


@app.post("/api/rankings", status_code=202)
def ranking(b: RankingIn):
    o = offer_by(b.offer_id)
    return accepted(JOBS.submit("ranking", lambda log: {"offer": offer_json(o), "applicants": _ranking(o, log)}))


class SummaryIn(BaseModel):
    qid: str
    offer_id: str


@app.post("/api/summaries", status_code=202)
def summary(b: SummaryIn):
    o = offer_by(b.offer_id)
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")

    def run(log):
        log("Passages du CV les plus proches de l'offre, sans la ligne du nom")
        log("Résumé par Qwen, puis vérification NLI de chaque phrase")
        text, units = engine.summary(engine.stored_profile(b.qid), o)
        return {"qid": b.qid, "summary": text,
                "units": [{"text": u.texte, "supported": u.supported, "p_entail": num(u.p_entail)} for u in units]}
    return accepted(JOBS.submit("summary", run))


class CounterfactualIn(BaseModel):
    qid: str
    variant: Literal["N1", "N2", "N3", "G1", "G2", "G3"]
    blind: bool = False
    offer_id: str


@app.post("/api/audit/counterfactual", status_code=202)
def counterfactual(b: CounterfactualIn):
    from offres.query import profile_query
    a = next((x for x in engine.applicants() if x["qid"] == b.qid), None)
    if a is None:
        raise HTTPException(404, "CV de démonstration inconnu")
    o = offer_by(b.offer_id)

    def run(log):
        log("Perturbation du CV extrait (une seule différence)" + (", puis masquage en amont" if b.blind else ""))
        try:
            ctrl, var, info = engine.perturbed_profiles(a, b.variant, b.blind)
        except Exception as ex:
            raise RuntimeError(f"variante impossible sur ce CV (il faut deux expériences datées) : {ex}") from ex
        log("Profil A1 des deux versions, score A3 sur l'offre")
        pair = engine.score([ctrl, var], [a["student"]] * 2, [o])
        others = [r["score"] for r in _ranking(o, log) if r["qid"] != b.qid]
        s0, s1 = pair[0]["score"], pair[1]["score"]
        side = lambda p: {"months": p.mois_experience_total, "query": profile_query(p),  # noqa: E731
                          "jobs": [x.intitule_normalise or x.intitule.valeur for x in p.experiences]}
        return {"delta": round(s1 - s0, 4), "score_control": num(s0), "score_variant": num(s1),
                "rank_control": 1 + sum(x > s0 for x in others), "rank_variant": 1 + sum(x > s1 for x in others),
                "pool": len(others) + 1, "control": side(ctrl), "variant": side(var),
                "info": {k: str(v) for k, v in info.items()}}
    return accepted(JOBS.submit("counterfactual", run))


# ---------------------------------------------------------------- the React front end

if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file() and DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
