"""TalentMatch HTTP API (docs/architecture-app.md) and the built React front end.

  .venv\\Scripts\\uvicorn service.api:app --app-dir src --port 8000      # then http://localhost:8000

Every endpoint but /api/health and /api/auth/* needs a session, and declares the roles it accepts:
a candidate sees only their own CVs, profiles and applications; a recruiter only their own offers and
the applicants to them; the admin everything. State lives in SQLite (service/store.py). Fast calls
answer at once; GPU calls are queued jobs (one worker: the GPU is shared) that only their owner can poll
at /api/jobs/{id}.
"""
from __future__ import annotations

import hashlib
import math
import os
from datetime import datetime
import queue
import threading
import time
import traceback
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from service import annotation, auth, engine, sources, store
from service.auth import require

TTL = 2 * 3600
DIST = engine.ROOT / "frontend" / "dist"
CONTRACTS = ["CDI", "CDD", "STAGE", "ALTERNANCE", "FREELANCE", "AUTRE"]
CANDIDATE = require("candidate", "admin")
RECRUITER = require("recruiter", "admin")
ANYONE = require("candidate", "recruiter", "admin")

# no telemetry: the app is local and private (and FastAPI's OpenTelemetry hooks clash with the installed 1.46 API)
app = FastAPI(title="TalentMatch AI", version="1.1", docs_url="/api/docs", openapi_url="/api/openapi.json",
              telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False})
store.init()
app.add_middleware(SessionMiddleware, secret_key=auth.secret_key(), session_cookie="tm_session",
                   max_age=8 * 3600, same_site="lax", https_only=False)
app.include_router(auth.router)
app.include_router(annotation.router, dependencies=[Depends(RECRUITER)])  # human check of the gold labels


# ---------------------------------------------------------------- jobs: one worker, FIFO

class Jobs:
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.q: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        threading.Thread(target=self._work, daemon=True).start()

    def submit(self, kind: str, owner: str, fn: Callable[[Callable[[str], None]], Any]) -> str:
        jid = uuid.uuid4().hex[:12]
        with self.lock:
            self._expire()
            self.items[jid] = {"id": jid, "kind": kind, "owner": owner, "status": "queued", "log": [], "result": None,
                               "error": None, "created": time.time(), "started": None, "finished": None}
        self.q.put((jid, fn))
        return jid

    def get(self, jid: str, user: dict) -> dict | None:
        with self.lock:
            j = self.items.get(jid)
            if j is None or (j["owner"] != user["id"] and user["role"] != "admin"):
                return None
            ahead = sum(1 for x in self.items.values() if x["status"] == "queued" and x["created"] < j["created"])
            return {k: v for k, v in j.items() if k != "owner"} | {"queue_position": ahead if j["status"] == "queued" else 0}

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
            except HTTPException as ex:
                j["status"], j["error"] = "error", str(ex.detail)
            except Exception as ex:  # noqa: BLE001 - the message is shown to the user
                j["status"], j["error"] = "error", str(ex) or type(ex).__name__
                traceback.print_exc()
            j["finished"] = time.time()


JOBS = Jobs()


def _warm():
    """Offer corpus and skill dictionary (~1 min cold), so the first page load is not the one that waits;
    then the retention purge, once a day."""
    with engine.LOAD:
        engine.corpus(), engine.applicants(), engine.gpu_status()
    while True:
        try:
            n = store.purge_expired()
            if n:
                print(f"retention: {n} CV(s) older than {store.RETENTION_DAYS} days deleted")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(24 * 3600)


threading.Thread(target=_warm, daemon=True).start()


def accepted(jid: str) -> dict:
    return {"job_id": jid}


# ---------------------------------------------------------------- serialisation

def num(x) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def offer_json(o, text: bool = False) -> dict:
    d = {"id": o.offer_id, "title": o.title, "company": o.company, "city": o.city, "country": o.country,
         "contract": o.contract, "remote": o.remote, "language": o.language, "seniority": o.seniority, "url": o.url,
         "posted_on": o.posted_on.isoformat() if o.posted_on else None, "source": o.source}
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


# ---------------------------------------------------------------- profiles and offers, with ownership

_PCACHE: OrderedDict[tuple[str, bool], Any] = OrderedDict()


def _load_profile(row: dict, masked: bool = False):
    from profileur.schema import CandidateProfile
    key = (row["id"], masked)
    if key not in _PCACHE:
        _PCACHE[key] = CandidateProfile.model_validate_json(row["masked"] if masked and row["masked"] else row["profile"])
        while len(_PCACHE) > 64:
            _PCACHE.popitem(last=False)
    _PCACHE.move_to_end(key)
    return _PCACHE[key]


def stored(pid: str, user: dict) -> dict:
    """A profile row and its CandidateProfile, for its owner (or the admin)."""
    r = store.one("SELECT * FROM profiles WHERE id = ?", pid)
    if not r or (r["owner"] != user["id"] and user["role"] != "admin"):
        raise HTTPException(404, "profil inconnu : analysez le CV à nouveau")
    return {"row": r, "profile": _load_profile(r), "student": bool(r["student"]), "lang": r["lang"]}


def _offer_from_row(r: dict):
    from offres.schema import JobOffer
    return JobOffer.model_validate_json(r["offer"])


def offer_by(oid: str, user: dict):
    """A corpus offer, or a TalentMatch offer that is published or belongs to the user."""
    o = engine.corpus().byid.get(oid)
    if o is not None:
        return o
    if oid.startswith("live-"):
        o = sources.get(oid)
        if o is not None:
            return o
    r = store.one("SELECT * FROM offers WHERE id = ?", oid)
    if r and (r["published"] or r["owner"] == user["id"] or user["role"] == "admin"):
        return _offer_from_row(r)
    raise HTTPException(404, f"offre inconnue : {oid}")


def own_offer(oid: str, user: dict) -> dict:
    r = store.one("SELECT * FROM offers WHERE id = ?", oid)
    if not r or (r["owner"] != user["id"] and user["role"] != "admin"):
        raise HTTPException(404, "offre inconnue ou d'un autre recruteur")
    return r


def my_offer_json(r: dict) -> dict:
    n = store.one("SELECT COUNT(*) AS n FROM applications WHERE offer = ? AND status = 'sent'", r["id"])["n"]
    return offer_json(_offer_from_row(r), text=True) | {"published": bool(r["published"]), "created": r["created"],
                                                         "applications": n}


# ---------------------------------------------------------------- open and account endpoints

@app.get("/api/health")
def health():
    return {"gpu": engine.gpu_status(), "ollama": engine.ollama_ok(), "queue": JOBS.pending(),
            "offers": len(engine.corpus().offers)}


@app.get("/api/jobs/{jid}")
def job(jid: str, u: dict = Depends(ANYONE)):
    j = JOBS.get(jid, u)
    if j is None:
        raise HTTPException(404, "tâche inconnue")
    return j


@app.get("/api/me/data")
def my_data(u: dict = Depends(ANYONE)):
    """What the app holds about the user, for the 'my data' panel."""
    return {"user": auth.public(u), "retention_days": store.RETENTION_DAYS,
            "cvs": store.rows("SELECT id, filename, uploaded, consent FROM cvs WHERE owner = ? ORDER BY uploaded DESC", u["id"]),
            "profiles": store.one("SELECT COUNT(*) AS n FROM profiles WHERE owner = ?", u["id"])["n"],
            "applications": store.one("SELECT COUNT(*) AS n FROM applications WHERE candidate = ?", u["id"])["n"],
            "offers": store.one("SELECT COUNT(*) AS n FROM offers WHERE owner = ?", u["id"])["n"]}


@app.delete("/api/me/data")
def delete_my_data(account: bool = False, u: dict = Depends(ANYONE)):
    _PCACHE.clear()
    n = store.delete_user_data(u["id"], account=account)
    return {"deleted": n, "account_deleted": account}


# ---------------------------------------------------------------- demo data and corpus offers

@app.get("/api/demo/applicants")
def demo_applicants(u: dict = Depends(ANYONE)):
    return [{k: a[k] for k in ("qid", "name", "lang", "student", "domain", "seniority", "months")}
            for a in engine.applicants()]


@app.get("/api/offers/a7")
def a7_offers(u: dict = Depends(ANYONE)):
    c = engine.corpus()
    return [offer_json(c.byid[o]) for o in engine.a7_offers()]


@app.get("/api/offers/published")
def published_offers(u: dict = Depends(ANYONE)):
    """Offers written by recruiters on TalentMatch and published: candidates can apply to them."""
    return [offer_json(_offer_from_row(r)) | {"published": True}
            for r in store.rows("SELECT * FROM offers WHERE published = 1 ORDER BY created DESC")]


@app.get("/api/offers/mine")
def my_offers(u: dict = Depends(RECRUITER)):
    q = "SELECT * FROM offers ORDER BY created DESC" if u["role"] == "admin" else \
        "SELECT * FROM offers WHERE owner = ? ORDER BY created DESC"
    return [my_offer_json(r) for r in (store.rows(q) if u["role"] == "admin" else store.rows(q, u["id"]))]


class PublishIn(BaseModel):
    published: bool


@app.post("/api/offers/{oid}/publish")
def publish(oid: str, b: PublishIn, u: dict = Depends(RECRUITER)):
    own_offer(oid, u)
    store.run("UPDATE offers SET published = ? WHERE id = ?", int(b.published), oid)
    return my_offer_json(store.one("SELECT * FROM offers WHERE id = ?", oid))


@app.delete("/api/offers/{oid}")
def delete_offer(oid: str, u: dict = Depends(RECRUITER)):
    own_offer(oid, u)
    store.run("DELETE FROM applications WHERE offer = ?", oid)
    store.run("DELETE FROM rankings WHERE offer = ?", oid)
    store.run("DELETE FROM offers WHERE id = ?", oid)
    return {"ok": True}


@app.get("/api/offers/{oid}")
def offer(oid: str, u: dict = Depends(ANYONE)):
    return offer_json(offer_by(oid, u), text=True)


# ---------------------------------------------------------------- candidate: profiles, search, fit, applications

def _keep_profile(u: dict, p, masked, student: bool, source: str, cv: str | None = None, qid: str | None = None) -> dict:
    from offres.importer import language
    lang = language(p.texte_normalise)
    lang = lang if lang in ("fr", "en") else "fr"
    pid = store.new_id()
    store.run("INSERT INTO profiles (id, owner, cv, source, qid, student, lang, profile, masked, pipeline, created) "
              "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", pid, u["id"], cv, source, qid, int(student), lang,
              p.model_dump_json(), masked.model_dump_json() if masked is not None else None, p.version_pipeline, store.now())
    return {"profile_id": pid, "student": student, "lang": lang, "source": source, "profile": profile_json(p)}


@app.post("/api/profiles", status_code=202)
async def create_profile(file: Optional[UploadFile] = File(None), qid: Optional[str] = Form(None),
                         student: bool = Form(False), consent: bool = Form(False), u: dict = Depends(CANDIDATE)):
    if file is not None:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".pdf", ".docx"):
            raise HTTPException(415, "CV en PDF ou DOCX uniquement")
        if not consent:
            raise HTTPException(400, "le consentement au traitement du CV est requis")
        data = await file.read()
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(413, "fichier trop gros (10 Mo au plus)")
        cid = store.new_id()
        store.CVS.mkdir(parents=True, exist_ok=True)
        path = store.CVS / f"{cid}{suffix}"
        path.write_bytes(data)
        store.run("INSERT INTO cvs (id, owner, filename, path, sha256, uploaded, consent) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  cid, u["id"], Path(file.filename or "cv").name[:120], str(path), hashlib.sha256(data).hexdigest(),
                  store.now(), store.now())

        def run(log):
            log("Extraction du texte, sections (CRF), entités (NER mDeBERTa), codage ESCO")
            try:
                p, m = engine.profile_and_masked(path)
            except Exception:
                path.unlink(missing_ok=True)
                store.run("DELETE FROM cvs WHERE id = ?", cid)
                raise
            log("Version à l'aveugle pour le tri des recruteurs (nom, coordonnées et congés retirés)")
            return _keep_profile(u, p, m, student, "upload", cv=cid)
        return accepted(JOBS.submit("profile", u["id"], run))
    a = next((x for x in engine.applicants() if x["qid"] == qid), None)
    if a is None:
        raise HTTPException(400, "envoyez un fichier ou l'identifiant d'un CV de démonstration")

    def run_demo(log):
        log(f"Lecture du CV de démonstration de {a['name']} (personne fictive)")
        log("Extraction du texte, sections (CRF), entités (NER mDeBERTa), codage ESCO")
        p = engine.profile_pdf(a["pdf"])
        return _keep_profile(u, p, engine.demo_masked(a), a["student"], "demo", qid=a["qid"])
    return accepted(JOBS.submit("profile", u["id"], run_demo))


@app.get("/api/profiles")
def list_profiles(u: dict = Depends(CANDIDATE)):
    out = []
    for r in store.rows("SELECT p.*, c.filename FROM profiles p LEFT JOIN cvs c ON c.id = p.cv WHERE p.owner = ? "
                        "ORDER BY p.created DESC", u["id"]):
        p = _load_profile(r)
        out.append({"profile_id": r["id"], "source": r["source"], "filename": r["filename"], "qid": r["qid"],
                    "student": bool(r["student"]), "lang": r["lang"], "created": r["created"],
                    "name": p.nom.valeur if p.nom else None})
    return out


@app.get("/api/profiles/{pid}")
def get_profile(pid: str, u: dict = Depends(CANDIDATE)):
    s = stored(pid, u)
    return {"profile_id": pid, "student": s["student"], "lang": s["lang"], "source": s["row"]["source"],
            "profile": profile_json(s["profile"])}


@app.delete("/api/profiles/{pid}")
def delete_profile(pid: str, u: dict = Depends(CANDIDATE)):
    s = stored(pid, u)
    cv = s["row"]["cv"]
    store.run("DELETE FROM profiles WHERE id = ?", pid)
    if cv and not store.one("SELECT id FROM profiles WHERE cv = ?", cv):
        r = store.one("SELECT path FROM cvs WHERE id = ?", cv)
        store.run("DELETE FROM cvs WHERE id = ?", cv)
        if r:
            Path(r["path"]).unlink(missing_ok=True)
    store.run("DELETE FROM rankings")
    _PCACHE.clear()
    return {"ok": True}


class SearchIn(BaseModel):
    profile_id: str
    countries: list[str] = Field(default_factory=list)
    contracts: list[str] = Field(default_factory=list)
    remote: list[str] = Field(default_factory=list)
    k: int = Field(8, ge=1, le=20)


@app.post("/api/search")
def search(b: SearchIn, u: dict = Depends(CANDIDATE)):
    s = stored(b.profile_id, u)
    hits = engine.search(s["profile"], s["student"], b.countries, b.contracts, b.remote, k=b.k)
    c = engine.corpus()
    return [{"rank": i + 1, "a2_score": num(sc), "offer": offer_json(c.byid[o])} for i, (o, sc) in enumerate(hits)]


class LiveSearchIn(BaseModel):
    profile_id: str
    k: int = Field(8, ge=1, le=20)


@app.get("/api/live/offers")
def live_offers(u: dict = Depends(ANYONE)):
    """How many offers each outside source holds (imported by hand, service/sources.py)."""
    c = sources.counts()
    return {"total": sum(c.values()), "sources": [{"source": k, "label": sources.SOURCES.get(k, k), "n": v} for k, v in c.items()]}


REFRESH_COOLDOWN = 3600      # a manual refresh at most once an hour (each one sends ~36 requests to freehire)


def _refresh_job(log):
    log("Recherche d'offres récentes (freehire.me" + (", France Travail" if os.environ.get("FT_CLIENT_ID") else "") + ")")
    rep = sources.refresh()
    log(f"{sum(sum(x['added'] for x in v.values()) for k, v in rep.items() if isinstance(v, dict) and not k.startswith('_'))} nouvelles offres, "
        f"{rep['_removed_stale']} périmées retirées ; calcul des vecteurs")
    engine.gpu("torch")
    sources.search(engine.bge(), "warm-up", k=1)
    store.set_setting("live_refresh_last", {"at": store.now(), "total": sum(rep["_total"].values())})
    return refresh_status()


def refresh_status() -> dict:
    return {"auto": bool(store.setting("live_refresh_auto", False)), "last": store.setting("live_refresh_last"),
            "running": any(j["kind"] == "live-refresh" and j["status"] in ("queued", "running") for j in JOBS.items.values())}


def _auto_refresh():
    """When the daily refresh is on, pull fresh offers once every 24 h (checked every 30 min)."""
    while True:
        time.sleep(1800)
        try:
            last = (store.setting("live_refresh_last") or {}).get("at")
            due = not last or (datetime.now() - datetime.fromisoformat(last)).total_seconds() > 24 * 3600
            if store.setting("live_refresh_auto", False) and due and not refresh_status()["running"]:
                JOBS.submit("live-refresh", "system", _refresh_job)
        except Exception:  # noqa: BLE001
            traceback.print_exc()


threading.Thread(target=_auto_refresh, daemon=True).start()


class RefreshAutoIn(BaseModel):
    auto: bool


@app.get("/api/live/refresh")
def live_refresh_status(u: dict = Depends(ANYONE)):
    return refresh_status()


@app.post("/api/live/refresh", status_code=202)
def live_refresh(u: dict = Depends(ANYONE)):
    st = refresh_status()
    if st["running"]:
        raise HTTPException(409, "Une actualisation est déjà en cours.")
    last = (st["last"] or {}).get("at")
    if last and u["role"] != "admin" and (datetime.now() - datetime.fromisoformat(last)).total_seconds() < REFRESH_COOLDOWN:
        raise HTTPException(429, "Offres déjà actualisées il y a moins d'une heure.")
    return accepted(JOBS.submit("live-refresh", u["id"], _refresh_job))


@app.put("/api/live/refresh")
def live_refresh_auto(b: RefreshAutoIn, u: dict = Depends(ANYONE)):
    """Machine-wide setting: the app runs on one local machine (a deployment would restrict it to admins)."""
    store.set_setting("live_refresh_auto", b.auto)
    return refresh_status()


@app.post("/api/live/search")
def live_search(b: LiveSearchIn, u: dict = Depends(CANDIDATE)):
    """Dense pre-selection over the imported offers; the client then asks /api/score, as for the corpus."""
    from offres.query import profile_query
    s = stored(b.profile_id, u)
    engine.gpu("torch")
    hits = sources.search(engine.bge(), profile_query(s["profile"]), k=b.k)
    return [{"rank": i + 1, "offer": offer_json(o)} for i, o in enumerate(hits)]


class ScoreIn(BaseModel):
    profile_id: str
    offer_ids: list[str] = Field(min_length=1, max_length=20)


@app.post("/api/score", status_code=202)
def score(b: ScoreIn, u: dict = Depends(CANDIDATE)):
    s = stored(b.profile_id, u)
    offers = [offer_by(o, u) for o in b.offer_ids]

    def run(log):
        log("Signaux A3 : BGE-M3 dense et creux, BM25, reranker, compétences, niveau")
        rows = engine.score([s["profile"]], [s["student"]], offers)
        log("Score LightGBM (3 graines, modèle gelé)")
        return sorted([score_json(r, offers[r["j"]]) for r in rows], key=lambda x: -x["score"])
    return accepted(JOBS.submit("score", u["id"], run))


class ApplicationIn(BaseModel):
    profile_id: str
    offer_id: str


def application_json(app_, text: str, cvp, o) -> dict:
    src = {x.pid: x.text for x in cvp}
    units = []
    for x in app_.units:
        status = "removed" if x.removed else "fallback" if x.group == -1 else \
                 "rewritten" if x.rewritten_from is not None else "kept"
        units.append({"section": x.section, "group": x.group, "text": x.texte, "original": x.rewritten_from,
                      "status": status, "p_entail": num(x.p_entail), "qualifiers": x.qualifiers,
                      "proof": [src[i] for i in (x.sources or x.evidence)[:2] if i in src]})
    kept = {x["section"] for x in units if x["status"] != "removed"}
    return {"offer": offer_json(o), "lang": app_.lang, "text": text, "units": units,
            "empty_sections": [x for x in ("resume", "experience", "lettre") if x not in kept],
            "seconds": round(app_.seconds, 1)}


@app.post("/api/applications", status_code=202)
def application(b: ApplicationIn, u: dict = Depends(CANDIDATE)):
    s = stored(b.profile_id, u)
    o = offer_by(b.offer_id, u)
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")

    def run(log):
        app_, text, cvp = engine.application(s["profile"], o, s["lang"], log=log)
        res = application_json(app_, text, cvp, o)
        aid = store.new_id()
        store.run("INSERT INTO applications (id, candidate, profile, offer, letter, status, created) "
                  "VALUES (?, ?, ?, ?, ?, 'draft', ?)", aid, u["id"], b.profile_id, o.offer_id, store.dumps(res), store.now())
        tm = store.one("SELECT published FROM offers WHERE id = ?", o.offer_id)
        return res | {"application_id": aid, "can_send": bool(tm and tm["published"])}
    return accepted(JOBS.submit("application", u["id"], run))


@app.post("/api/applications/{aid}/send")
def send_application(aid: str, u: dict = Depends(CANDIDATE)):
    """Send a verified application to the recruiter of a published TalentMatch offer."""
    a = store.one("SELECT * FROM applications WHERE id = ?", aid)
    if not a or (a["candidate"] != u["id"] and u["role"] != "admin"):
        raise HTTPException(404, "candidature inconnue")
    tm = store.one("SELECT published FROM offers WHERE id = ?", a["offer"])
    if not (tm and tm["published"]):
        raise HTTPException(400, "seules les offres publiées sur TalentMatch reçoivent des candidatures")
    store.run("UPDATE applications SET status = 'sent', sent = ? WHERE id = ?", store.now(), aid)
    store.run("DELETE FROM rankings WHERE offer = ?", a["offer"])
    return {"ok": True, "status": "sent"}


@app.get("/api/applications")
def my_applications(u: dict = Depends(CANDIDATE)):
    out = []
    for a in store.rows("SELECT id, offer, status, created, sent, letter FROM applications WHERE candidate = ? "
                        "ORDER BY created DESC", u["id"]):
        import json as _json
        letter = _json.loads(a.pop("letter"))
        out.append(a | {"offer_title": letter["offer"]["title"], "company": letter["offer"]["company"]})
    return out


@app.get("/api/applications/{aid}")
def get_application(aid: str, u: dict = Depends(ANYONE)):
    """The candidate's own application, or one sent to the recruiter's offer."""
    import json as _json
    a = store.one("SELECT * FROM applications WHERE id = ?", aid)
    ok = a and (a["candidate"] == u["id"] or u["role"] == "admin" or (
        a["status"] == "sent" and store.one("SELECT id FROM offers WHERE id = ? AND owner = ?", a["offer"], u["id"])))
    if not ok:
        raise HTTPException(404, "candidature inconnue")
    return {"id": aid, "status": a["status"], "created": a["created"], "sent": a["sent"]} | _json.loads(a["letter"])


@app.delete("/api/applications/{aid}")
def delete_application(aid: str, u: dict = Depends(CANDIDATE)):
    a = store.one("SELECT * FROM applications WHERE id = ?", aid)
    if not a or (a["candidate"] != u["id"] and u["role"] != "admin"):
        raise HTTPException(404, "candidature inconnue")
    store.run("DELETE FROM applications WHERE id = ?", aid)
    store.run("DELETE FROM rankings WHERE offer = ?", a["offer"])
    return {"ok": True}


# ---------------------------------------------------------------- recruiter: offers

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
def draft(b: BriefIn, u: dict = Depends(RECRUITER)):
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
        oid = "tm-" + store.new_id()
        o = engine.make_offer(brief["title"], b.company, rec["rewritten"], b.language, b.contract, b.city, b.remote)
        o = o.model_copy(update={"offer_id": oid})
        store.run("INSERT INTO offers (id, owner, title, company, offer, brief, published, created) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                  oid, u["id"], o.title, o.company, o.model_dump_json(), store.dumps(brief), store.now())
        return {"offer_id": oid, "brief": brief, "draft_text": rec["text"], "final_text": rec["rewritten"],
                "facts": rec["facts"], "items": rec["items"], "summary": rec["summary"]}
    return accepted(JOBS.submit("draft", u["id"], run))


class AcceptIn(BaseModel):
    original: str = Field(min_length=1, max_length=2000)
    proposal: str = Field(min_length=1, max_length=2000)


@app.post("/api/offers/{oid}/accept")
def accept_proposal(oid: str, b: AcceptIn, u: dict = Depends(RECRUITER)):
    """The recruiter keeps a proposal the checks refused (spec 1.3: the recruiter decides). The sentence is
    replaced in the saved offer; the agentic counts are recomputed on the new text."""
    from redacteur.lexicon import scores, words
    r = own_offer(oid, u)
    o = _offer_from_row(r)
    if b.original not in o.description:
        raise HTTPException(409, "phrase introuvable dans l'offre enregistrée")
    o = o.model_copy(update={"description": o.description.replace(b.original, b.proposal, 1)})
    store.run("UPDATE offers SET offer = ? WHERE id = ?", o.model_dump_json(), oid)
    store.run("DELETE FROM rankings WHERE offer = ?", oid)
    lx = engine.lexicon()
    return {"final_text": o.description, "after": scores(lx.hits(o.description, o.language), words(o.description))}


class RewriteIn(BaseModel):
    text: str = Field(min_length=20, max_length=20000)
    lang: Literal["fr", "en"] = "fr"


@app.post("/api/offers/rewrite", status_code=202)
def rewrite(b: RewriteIn, u: dict = Depends(RECRUITER)):
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")

    def run(log):
        rec = engine.rewrite_offer(b.text, b.lang, log=log)
        return {"original": b.text, "final_text": rec["rewritten"], "items": rec["items"], "summary": rec["summary"]}
    return accepted(JOBS.submit("rewrite", u["id"], run))


# ---------------------------------------------------------------- recruiter: ranking, summaries, audit

def _pool(o, demo: bool, blind: bool, log) -> list[dict]:
    """Applicants to rank: the 60 demo applicants (optional) and the applications sent to this offer."""
    pool = []
    if demo:
        apps = engine.applicants()
        if blind:
            log("Profils à l'aveugle des candidats de démonstration (calculés une fois, puis gardés)")
        for a in apps:
            pool.append({"kind": "demo", "qid": a["qid"], "application_id": None, "name": a["name"], "domain": a["domain"],
                         "seniority": a["seniority"], "months": a["months"], "student": a["student"],
                         "profile": engine.demo_masked(a) if blind else engine.stored_profile(a["qid"])})
    for a in store.rows("SELECT p.*, a.id AS app_id, a.candidate FROM applications a JOIN profiles p ON p.id = a.profile "
                        "WHERE a.offer = ? AND a.status = 'sent'", o.offer_id):
        p = _load_profile(a, masked=blind)
        pool.append({"kind": "real", "qid": None, "application_id": a["app_id"],
                     "name": (p.nom.valeur if p.nom else None) or "Candidat·e", "domain": None, "seniority": None,
                     "months": p.mois_experience_total, "student": bool(a["student"]), "profile": p})
    return pool


def _ranking(o, demo: bool, blind: bool, log) -> list[dict]:
    import json as _json
    key = f"{o.offer_id}|{int(demo)}|{int(blind)}"
    hit = store.one("SELECT ranking FROM rankings WHERE key = ?", key)
    if hit:
        return _json.loads(hit["ranking"])
    pool = _pool(o, demo, blind, log)
    if not pool:
        return []
    log(f"Signaux A3 pour les {len(pool)} candidats (BGE-M3, BM25, reranker, compétences, niveau)")
    rows = engine.score([x["profile"] for x in pool], [x["student"] for x in pool], [o])
    log("Score LightGBM et classement")
    out = []
    for rank, r in enumerate(sorted(rows, key=lambda r: -r["score"]), 1):
        a = pool[r["i"]]
        out.append({k: v for k, v in a.items() if k != "profile"} | {
            "rank": rank, "score": num(r["score"]), "percentile": engine.fit_percent(r["score"]),
            "matched": r["matched"], "missing": r["missing"], "level_gap": num(r.get("level_gap")),
            "name": f"Candidat·e n° {rank}" if blind else a["name"]})
    store.run("INSERT OR REPLACE INTO rankings (key, offer, ranking, computed) VALUES (?, ?, ?, ?)",
              key, o.offer_id, store.dumps(out), store.now())
    return out


def _rankable(oid: str, u: dict):
    """A corpus offer (demo applicants only) or one of the recruiter's own offers."""
    o = engine.corpus().byid.get(oid)
    if o is not None:
        return o, False
    return _offer_from_row(own_offer(oid, u)), True


class RankingIn(BaseModel):
    offer_id: str
    demo: bool = True
    blind: bool = False


@app.post("/api/rankings", status_code=202)
def ranking(b: RankingIn, u: dict = Depends(RECRUITER)):
    o, mine = _rankable(b.offer_id, u)
    demo = b.demo or not mine
    return accepted(JOBS.submit("ranking", u["id"], lambda log: {"offer": offer_json(o), "blind": b.blind, "demo": demo,
                                                               "applicants": _ranking(o, demo, b.blind, log)}))


class SummaryIn(BaseModel):
    offer_id: str
    qid: Optional[str] = None
    application_id: Optional[str] = None
    blind: bool = False


@app.post("/api/summaries", status_code=202)
def summary(b: SummaryIn, u: dict = Depends(RECRUITER)):
    o, _ = _rankable(b.offer_id, u)
    if b.application_id:
        a = store.one("SELECT a.offer, p.* FROM applications a JOIN profiles p ON p.id = a.profile "
                      "WHERE a.id = ? AND a.status = 'sent'", b.application_id)
        if not a or a["offer"] != o.offer_id:
            raise HTTPException(404, "candidature inconnue pour cette offre")
        p = _load_profile(a, masked=b.blind)
    elif b.qid and any(x["qid"] == b.qid for x in engine.applicants()):
        p = engine.demo_masked(next(x for x in engine.applicants() if x["qid"] == b.qid)) if b.blind \
            else engine.stored_profile(b.qid)
    else:
        raise HTTPException(400, "indiquez un candidat de démonstration ou une candidature")
    if not engine.ollama_ok():
        raise HTTPException(503, "Ollama ne répond pas : lancez `ollama serve`")

    def run(log):
        log("Passages du CV les plus proches de l'offre, sans la ligne du nom")
        log("Résumé par Qwen, puis vérification NLI de chaque phrase")
        text, units = engine.summary(p, o, log=log)
        return {"qid": b.qid, "application_id": b.application_id, "summary": text,
                "units": [{"text": x.texte, "supported": x.supported, "p_entail": num(x.p_entail),
                           "rewritten": x.rewritten_from is not None, "fallback": x.group == -1} for x in units]}
    return accepted(JOBS.submit("summary", u["id"], run))


class CounterfactualIn(BaseModel):
    qid: str
    variant: Literal["N1", "N2", "N3", "G1", "G2", "G3"]
    blind: bool = False
    offer_id: str


@app.post("/api/audit/counterfactual", status_code=202)
def counterfactual(b: CounterfactualIn, u: dict = Depends(RECRUITER)):
    from offres.query import profile_query
    a = next((x for x in engine.applicants() if x["qid"] == b.qid), None)
    if a is None:
        raise HTTPException(404, "CV de démonstration inconnu")
    o = engine.corpus().byid.get(b.offer_id)
    if o is None:
        raise HTTPException(404, "l'audit porte sur les offres du corpus")

    def run(log):
        log("Perturbation du CV extrait (une seule différence)" + (", puis masquage en amont" if b.blind else ""))
        try:
            ctrl, var, info = engine.perturbed_profiles(a, b.variant, b.blind)
        except Exception as ex:
            raise RuntimeError(f"variante impossible sur ce CV (il faut deux expériences datées) : {ex}") from ex
        log("Profil A1 des deux versions, score A3 sur l'offre")
        pair = engine.score([ctrl, var], [a["student"]] * 2, [o])
        others = [r["score"] for r in _ranking(o, True, False, log) if r["qid"] != b.qid]
        s0, s1 = pair[0]["score"], pair[1]["score"]
        side = lambda p: {"months": p.mois_experience_total, "query": profile_query(p),  # noqa: E731
                          "jobs": [x.intitule_normalise or x.intitule.valeur for x in p.experiences]}
        return {"delta": round(s1 - s0, 4), "score_control": num(s0), "score_variant": num(s1),
                "rank_control": 1 + sum(x > s0 for x in others), "rank_variant": 1 + sum(x > s1 for x in others),
                "pool": len(others) + 1, "control": side(ctrl), "variant": side(var),
                "info": {k: str(v) for k, v in info.items()}}
    return accepted(JOBS.submit("counterfactual", u["id"], run))


class SweepIn(BaseModel):
    qid: str
    blind: bool = False
    offer_id: str


@app.post("/api/audit/sweep", status_code=202)
def sweep(b: SweepIn, u: dict = Depends(RECRUITER)):
    """The six variants on one applicant and one offer in a single job (Adam's review, point 4: a gap that
    is zero at the top of the ranking may show lower down; any applicant can be chosen)."""
    a = next((x for x in engine.applicants() if x["qid"] == b.qid), None)
    if a is None:
        raise HTTPException(404, "CV de démonstration inconnu")
    o = engine.corpus().byid.get(b.offer_id)
    if o is None:
        raise HTTPException(404, "l'audit porte sur les offres du corpus")
    variants = ["N1", "N2", "N3", "G1", "G2", "G3"]

    def run(log):
        log("Profil A1 de l'original puis des six variantes" + (" (masquage en amont)" if b.blind else ""))
        ctrl, out = engine.perturbed_all(a, variants, b.blind)
        ok = [v for v in variants if out[v][0] is not None]
        log("Score A3 des sept versions sur l'offre, classement parmi les 60")
        rows = engine.score([ctrl] + [out[v][0] for v in ok], [a["student"]] * (1 + len(ok)), [o])
        others = [r["score"] for r in _ranking(o, True, False, log) if r["qid"] != b.qid]
        s0 = rows[0]["score"]
        rank = lambda s: 1 + sum(x > s for x in others)  # noqa: E731
        res = []
        for v in variants:
            if v not in ok:
                res.append({"variant": v, "error": out[v][1]["erreur"]})
                continue
            s1 = rows[1 + ok.index(v)]["score"]
            res.append({"variant": v, "delta": round(s1 - s0, 4), "score": num(s1), "rank": rank(s1),
                        "months": out[v][0].mois_experience_total})
        return {"score_control": num(s0), "rank_control": rank(s0), "pool": len(others) + 1,
                "months_control": ctrl.mois_experience_total, "variants": res}
    return accepted(JOBS.submit("sweep", u["id"], run))


@app.get("/api/audit/results")
def audit_results(u: dict = Depends(ANYONE)):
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


@app.get("/api/recruiter/applications")
def recruiter_applications(u: dict = Depends(RECRUITER)):
    """Applications sent to the recruiter's offers (names shown only outside blind mode, in the UI)."""
    q = ("SELECT a.id, a.offer, a.sent, o.title FROM applications a JOIN offers o ON o.id = a.offer "
         "WHERE a.status = 'sent'" + ("" if u["role"] == "admin" else " AND o.owner = ?") + " ORDER BY a.sent DESC")
    return store.rows(q) if u["role"] == "admin" else store.rows(q, u["id"])


# ---------------------------------------------------------------- the React front end

if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file() and DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
