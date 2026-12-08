"""Service layer of TalentMatch (FastAPI and Streamlit front ends): each agent called as it was evaluated, nothing re-tuned.

A1 profile (profileur) · A2 pre-selection = RRF of BM25 and dense e5-esco + level rerank, chosen by the
model benchmark (reports/bench_choices.md, confirmed on the fresh test, reports/bench_fresh.md) · A3/A7 score = frozen LightGBM (3 seeds) on BGE-M3, BM25, reranker, skill and level
features · A4 application = rag_schema + NLI verifier + one rewrite · A6 offer writer · A8
counterfactual perturbation and blind mask.

One 6 GB GPU is shared: the PyTorch models (A1, BGE-M3, reranker, NLI) and the Ollama LLM (Qwen 2.5 7B)
never sit on it together. `gpu("torch")` unloads Qwen, `gpu("llm")` drops the cached PyTorch models.
"""
from __future__ import annotations

import csv
import gc
import json
import math
import re
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import threading
from functools import lru_cache

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
for _p in (ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

CORPUS = DATA / "offers" / "corpus_2026-12-02.jsonl"
EVAL = DATA / "offers" / "eval"
SEEDS = [42, 43, 44]
RAG_LINES = 24
# transformers' from_pretrained sets process-wide state while it builds a model, so two models loading
# at once in two threads break each other ("Cannot copy out of meta tensor"). The start-up warm-up and
# the GPU job worker both hold this lock while they run.
LOAD = threading.RLock()


# ---------------------------------------------------------------- GPU sharing

def _ollama_loaded() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=5) as r:
            return bool(json.load(r).get("models"))
    except Exception:
        return False


def ollama_ok() -> bool:
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3).read()
        return True
    except Exception:
        return False


def gpu(kind: str) -> None:
    """Make room on the GPU for 'torch' models or for the 'llm'."""
    if kind == "llm":
        profiler.cache_clear()
        bge.cache_clear()
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
    elif _ollama_loaded():
        from candidature.generate import unload
        try:
            unload()
        except Exception:
            pass


def gpu_status() -> str:
    try:
        import torch
        if not torch.cuda.is_available():
            return "CPU"
        return torch.cuda.get_device_name(0).replace("NVIDIA GeForce ", "")
    except Exception:
        return "CPU"


# ---------------------------------------------------------------- cached resources

@dataclass
class Corpus:
    offers: list
    byid: dict
    index: dict
    pre: object
    skills: object


def corpus() -> Corpus:
    with LOAD:
        return _corpus()


@lru_cache(maxsize=1)
def _corpus() -> Corpus:
    from offres.importer import load_corpus
    from offres.dense import DenseIndex
    from offres.preselect import Preselector
    from profileur.entities import SkillDictionary
    offers = load_corpus(CORPUS)
    return Corpus(offers, {o.offer_id: o for o in offers}, {o.offer_id: i for i, o in enumerate(offers)},
                  Preselector(offers, DenseIndex(offers, DATA / "models" / "e5_esco", cache=CORPUS, device="cpu")),
                  SkillDictionary.load(DATA / "models" / "skills.json"))


@lru_cache(maxsize=1)
def profiler():
    from profileur.profile import Profiler
    return Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")


@lru_cache(maxsize=1)
def bge():
    from offres.encode import BgeM3
    return BgeM3()


@lru_cache(maxsize=1)
def boosters():
    import lightgbm as lgb
    return [lgb.Booster(model_file=str(DATA / "models" / f"a3_lgbm_seed{s}.txt")) for s in SEEDS]


@lru_cache(maxsize=1)
def lexicon():
    from redacteur.lexicon import Lexicon
    return Lexicon()


# ---------------------------------------------------------------- demo data (synthetic, invented people)

@lru_cache(maxsize=1)
def queries() -> dict:
    return {q["qid"]: q for q in json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"]}


@lru_cache(maxsize=1)
def applicants() -> list[dict]:
    """The 60 synthetic applicants of A7/A8: invented people, generated CVs."""
    from profileur.schema import CandidateProfile
    q = queries()
    man = {r["id"]: r for r in csv.DictReader((DATA / "output" / "manifest.csv").open(encoding="utf-8"))}
    pool = json.loads((ROOT / "splits" / "a8.json").read_text(encoding="utf-8"))["pool"]
    out = []
    for qid in pool:
        pid, lang = q[qid]["profile_id"], q[qid]["cv_lang"]
        p = CandidateProfile.model_validate_json((EVAL / "profiles" / f"{qid}.json").read_text(encoding="utf-8"))
        out.append({"qid": qid, "pid": pid, "lang": lang, "pdf": str(DATA / man[pid][f"{lang}_path"]),
                    "name": p.nom.valeur if p.nom else qid, "student": q[qid]["filters"]["contracts"] == ["STAGE"],
                    "domain": q[qid]["domain"], "seniority": q[qid]["seniority"],
                    "months": p.mois_experience_total})
    return out


def stored_profile(qid: str):
    from profileur.schema import CandidateProfile
    return CandidateProfile.model_validate_json((EVAL / "profiles" / f"{qid}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def a7_offers() -> list[str]:
    s = json.loads((ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))
    return list(s["test"]) + list(s["dev"])


# ---------------------------------------------------------------- A1

def profile_bytes(data: bytes, suffix: str):
    """A1 on an uploaded CV. The file lives in a temporary folder only while it is read."""
    gpu("torch")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / f"cv{suffix}"
        f.write_bytes(data)
        return profiler().profile(f, date.today())


def profile_pdf(path: str):
    gpu("torch")
    return profiler().profile(Path(path), date.today())


def masked_profile(path: str | Path, day: date | None = None):
    """A1 profile of the blind version of a CV (A8 mask: name line, contact details and personal-leave
    entries removed before A1), used by the recruiter's blind ranking and summaries."""
    from equite.perturb import mask
    from profileur.extract import extract
    gpu("torch")
    blind, _ = mask(extract(Path(path)), lexicon_a8())
    return profiler().profile_document(blind, day or date.today())


def profile_and_masked(path: str | Path, day: date | None = None):
    """A1 profile of a CV, and the profile of its blind version."""
    gpu("torch")
    day = day or date.today()
    return profiler().profile(Path(path), day), masked_profile(path, day)


def demo_masked(a: dict):
    """Blind profile of a demo applicant, computed once and kept in data/app/masked_demo/."""
    from profileur.schema import CandidateProfile
    f = DATA / "app" / "masked_demo" / f"{a['qid']}.json"
    if f.exists():
        return CandidateProfile.model_validate_json(f.read_text(encoding="utf-8"))
    m = masked_profile(a["pdf"], date(2026, 12, 2))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(m.model_dump_json(), encoding="utf-8")
    return m


# ---------------------------------------------------------------- A2

def search(p, student: bool, countries=(), contracts=(), remote=(), k: int = 10) -> list[tuple[str, float]]:
    from offres.query import profile_query
    from offres.schema import SearchFilters
    f = SearchFilters(countries=list(countries), contracts=list(contracts), remote=list(remote))
    return corpus().pre(profile_query(p), f, p.mois_experience_total, student, k=k)


# ---------------------------------------------------------------- A3 / A7 score

def _bm25(query: str, offer) -> float:
    """BM25 of one offer with the corpus statistics (also for an offer written in A6, not in the corpus)."""
    from offres.bm25 import tokens
    c = corpus()
    if offer.offer_id in c.index:
        return float(c.pre.bm25.bm25.get_scores(tokens(query))[c.index[offer.offer_id]])
    bm = c.pre.bm25.bm25
    doc = tokens(f"{offer.title} {offer.title} {offer.description}")
    tf = {}
    for t in doc:
        tf[t] = tf.get(t, 0) + 1
    s = 0.0
    for t in tokens(query):
        if t in tf:
            s += bm.idf.get(t, 0.0) * tf[t] * (bm.k1 + 1) / (tf[t] + bm.k1 * (1 - bm.b + bm.b * len(doc) / bm.avgdl))
    return s


def score(profiles: list, students: list[bool], offers: list) -> list[dict]:
    """A3 features and the frozen A3 LightGBM score for every (profile, offer) pair."""
    import numpy as np
    from a3_features import offer_passage, rerank_scores
    from offres.features import FEATURES, level_features, skill_features, skill_gaps
    from offres.query import profile_query
    gpu("torch")
    c = corpus()
    pq = [profile_query(p) for p in profiles]
    titles = [(t.splitlines()[0].removeprefix("Postes : ") if t.startswith("Postes") else t.splitlines()[0]) if t else ""
              for t in pq]
    rows = []
    for i, p in enumerate(profiles):
        for j, o in enumerate(offers):
            matched, missing = skill_gaps(c.skills, p, o)
            rows.append({"i": i, "j": j, "bm25": _bm25(pq[i], o), "matched": matched, "missing": missing,
                         **skill_features(c.skills, p, o), **level_features(p, o, students[i])})
    enc = bge()
    qd, qs = enc.encode(pq)
    td, _ = enc.encode([t or " " for t in titles])
    od, os_ = enc.encode([f"{o.title}\n{o.description}" for o in offers])
    otd, _ = enc.encode([o.title for o in offers])
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    for r in rows:
        a, b = r["i"], r["j"]
        r["cos_dense"] = dot(qd[a], od[b])
        r["cos_title"] = dot(td[a], otd[b])
        r["sparse"] = sum(w * os_[b].get(t, 0.0) for t, w in qs[a].items())
    for r, s in zip(rows, rerank_scores([(pq[r["i"]], offer_passage(offers[r["j"]])) for r in rows])):
        r["rerank"] = s
    X = np.array([[r[f] for f in FEATURES] for r in rows], dtype=float)
    pred = np.mean([m.predict(X) for m in boosters()], axis=0)
    for r, s in zip(rows, pred):
        r["score"] = float(s)
    return rows


@lru_cache(maxsize=1)
def _reference_scores() -> list[float]:
    """A3 scores of the (applicant, offer) pairs of A7 dev and test: the scale a score is read on."""
    out = []
    for s in ("dev", "test"):
        f = DATA / "a7" / f"features_{s}.json"
        if f.exists():
            out += [r["a7"] for r in json.loads(f.read_text(encoding="utf-8"))["rows"]]
    return sorted(out)


def fit_percent(s: float) -> int:
    """The A3 model is trained with a ranking objective (lambdarank): its score has no absolute unit. It is
    shown as a percentile among the pairs scored in A7 (100 = above all of them)."""
    ref = _reference_scores()
    if not ref:
        return int(round(100 / (1 + math.exp(-s))))
    import bisect
    return int(round(100 * bisect.bisect_left(ref, s) / len(ref)))


# ---------------------------------------------------------------- A4

def application(p, offer, cv_lang: str, log=lambda m: None):
    """rag_schema + NLI: the full A4 system of reports/a4.md."""
    from a4_build import offer_text
    from candidature.generate import generate, render
    from candidature.passages import cv_passages, offer_passages, profile_digest, select_blocks
    from offres.features import skill_gaps
    from offres.sections import split_sections
    lang = offer.language if offer.language in ("fr", "en") else cv_lang
    _, missing = skill_gaps(corpus().skills, p, offer)
    cvp = cv_passages(p.texte_normalise)
    ofp = offer_passages(offer.title, offer.company, offer.description)
    job = {"app_id": "demo", "lang": lang, "offer_id": offer.offer_id, "missing": missing,
           "offer_text": offer_text(offer), "cv_passages": [x.model_dump() for x in cvp],
           "offer_passages": [x.model_dump() for x in ofp], "digest": profile_digest(p),
           "cv_text": "\n".join(x.text for x in cvp)}
    log("Sélection des passages du CV les plus proches de l'offre (RAG, BGE-M3)")
    gpu("torch")
    focus = offer.title + "\n" + "\n".join(v for k, v in split_sections(offer.description) if k in ("missions", "profil"))
    vec, _ = bge().encode([focus[:4000]] + [x.text for x in cvp])
    sims = [sum(a * b for a, b in zip(vec[0], v)) for v in vec[1:]]
    job["rag"] = select_blocks(cvp, sims, max_lines=RAG_LINES)
    log("Rédaction par Qwen 2.5 7B, sortie contrainte par schéma, chaque phrase cite ses sources")
    gpu("llm")
    app = generate(job, "rag_schema")
    log("Vérification de chaque phrase contre le CV (NLI mDeBERTa)")
    gpu("torch")
    verify_units(app.units, cvp, ofp, lang, log)
    if not any(u.section == "resume" and not u.removed for u in app.units):
        log("Résumé vide après vérification : phrase factuelle tirée du profil A1, vérifiée elle aussi")
        app.units += resume_fallback(p, offer, cvp, ofp, lang)
    if sum(u.section == "lettre" and not u.removed for u in app.units) < 2:
        log("Lettre trop courte après vérification : phrases factuelles à la première personne, vérifiées elles aussi")
        app.units += letter_fallback(p, offer, cvp, ofp, lang)
    name = p.nom.valeur if p.nom else ""
    return app, render(app, name, subject=letter_subject(offer, lang)), cvp


def letter_subject(offer, lang: str) -> str:
    """The letter names the offer it answers (Adam's review, point 5: letters read as generic)."""
    from redacteur.draft import title_core
    t = title_core(offer.title) or offer.title
    co = f" — {offer.company}" if offer.company and offer.company != "—" else ""
    return (f"Objet : candidature au poste « {t} »{co}" if lang == "fr" else f"Re: application for the {t} position{co}")


def letter_fallback(p, offer, cvp, ofp, lang: str) -> list:
    """When the NLI check leaves fewer than 2 letter sentences (motivation the CV cannot back is removed),
    first-person factual sentences from the A1 profile: the current role or degree, and the offer's skills
    the CV shows. Checked by the same NLI; only the supported ones are kept (group -1: marked in the UI)."""
    from candidature.schema import Unit
    from candidature.verify import Verifier
    from offres.features import skill_gaps
    fr = lang == "fr"
    texts = []
    exps = sorted(p.experiences, key=lambda e: (e.en_cours, e.debut.valeur if e.debut else date.min), reverse=True)
    if exps:
        e = exps[0]
        t = (("Mon expérience la plus récente : " if fr else "My most recent role: ") + e.intitule.valeur.strip()
             + (((" chez " if fr else " at ") + e.employeur.valeur.strip()) if e.employeur else "") + ".")
        texts.append(t)
    else:
        eds = sorted(p.formations, key=lambda e: (e.en_cours, e.debut.valeur if e.debut else date.min), reverse=True)
        if eds:
            d = eds[0]
            texts.append(("Ma formation : " if fr else "My degree: ") + d.diplome.valeur.strip()
                         + (", " + d.etablissement.valeur.strip() if d.etablissement else "") + ".")
    have, _ = skill_gaps(corpus().skills, p, offer)
    if have:
        names = ", ".join(re.sub(r"\s*\(.*?\)", "", h) for h in have[:5])
        texts.append((f"Votre offre demande {names} : mon CV montre que je les ai déjà pratiquées." if fr
                      else f"Your offer asks for {names}: my CV shows I have already used them."))
    units = [Unit(section="lettre", group=-1, texte=t) for t in texts]
    if not units:
        return []
    gpu("torch")
    v = Verifier(enc=bge())
    v.check(units, cvp, ofp)
    del v
    for u in units:
        u.removed = not u.supported
    return [u for u in units if u.supported]


def _role_sentence(p, lang: str) -> str | None:
    """The latest job (or the degree for a student) as the CV wrote it: title, employer, start year."""
    fr = lang == "fr"
    exps = sorted(p.experiences, key=lambda e: (e.en_cours, e.debut.valeur if e.debut else date.min), reverse=True)
    if exps:
        e = exps[0]
        t = e.intitule.valeur.strip()
        if e.employeur:
            t += (" chez " if fr else " at ") + e.employeur.valeur.strip()
        if e.en_cours and e.debut:
            t += (" depuis " if fr else " since ") + str(e.debut.valeur.year)
        return t + "."
    eds = sorted(p.formations, key=lambda e: (e.en_cours, e.debut.valeur if e.debut else date.min), reverse=True)
    if eds:
        e = eds[0]
        t = e.diplome.valeur.strip() + (", " + e.etablissement.valeur.strip() if e.etablissement else "")
        return (("En cours : " if fr else "Ongoing: ") if e.en_cours else "") + t + "."
    return None


def resume_fallback(p, offer, cvp, ofp, lang: str) -> list:
    """When the NLI check empties the summary (its sentences synthesize, so they are hard to entail), two
    factual sentences built from extracted fields, checked by the same NLI; only the supported ones are kept.
    group -1 marks them for the interface."""
    from candidature.schema import Unit
    from candidature.verify import Verifier
    from offres.features import skill_gaps
    have, _ = skill_gaps(corpus().skills, p, offer)
    texts = [_role_sentence(p, lang)]
    if have:
        texts.append(("Compétences de l'offre présentes dans le CV : " if lang == "fr"
                      else "Skills from the offer shown in the CV: ") + ", ".join(re.sub(r"\s*\(.*?\)", "", h) for h in have[:6]) + ".")
    units = [Unit(section="resume", group=-1, texte=t) for t in texts if t]
    if not units:
        return []
    gpu("torch")
    v = Verifier(enc=bge())
    v.check(units, cvp, ofp)
    del v
    for u in units:
        u.removed = not u.supported
    return [u for u in units if u.supported]


# ---------------------------------------------------------------- A6

def _check_rewrite(rec: dict, original: str, lang: str) -> dict:
    from candidature.verify import Verifier
    from redacteur.rewrite import check, summary
    gpu("torch")
    nli = Verifier(enc=object())
    rec = check(rec, lang, lexicon(), corpus().skills, nli, 0.5)
    rec["summary"] = summary(original, rec["rewritten"], lang, lexicon())
    nli.release()
    return rec


def rewrite_offer(text: str, lang: str, log=lambda m: None) -> dict:
    from redacteur.rewrite import propose
    log("Repérage des termes genrés (lexique) puis propositions de Qwen phrase par phrase")
    gpu("llm")
    rec = propose(text, lang, lexicon())
    log("Contrôle de chaque proposition : sens conservé (NLI), compétences gardées, même langue")
    return _check_rewrite(rec, text, lang)


def draft_offer(b: dict, log=lambda m: None) -> dict:
    from redacteur.draft import draft, facts, render
    from redacteur.rewrite import propose
    log("Rédaction de l'offre à partir du brief (Qwen, sortie structurée)")
    gpu("llm")
    d = draft(b)
    text = render(b, d)
    log("Réécriture inclusive des phrases marquées")
    rec = propose(text, b["language"], lexicon())
    rec = _check_rewrite(rec, text, b["language"])
    rec.update(text=text, draft=d, facts=facts(b, rec["rewritten"], corpus().skills))
    return rec


def make_offer(title: str, company: str, text: str, lang: str, contract: str, city: str | None, remote: str):
    from offres.schema import JobOffer
    return JobOffer(offer_id="demo-offer", source="a6", url="", scraped_on=date.today(), title=title,
                    company=company or "—", city=city or None, remote=remote, contract=contract, language=lang,
                    description=text)


# ---------------------------------------------------------------- A7 summaries

def verify_units(units, cvp, ofp, lang, log=lambda m: None, clean=lambda t: t) -> None:
    """NLI check, one rewrite from the evidence for each unsupported sentence, re-check; sets u.removed.
    `clean` normalizes a rewrite before the re-check (A7: no pronoun subject)."""
    from candidature.verify import Verifier, rewrite
    gpu("torch")
    v = Verifier(enc=bge())
    v.check(units, cvp, ofp)
    flagged = [u for u in units if not u.supported]
    if flagged:
        log(f"{len(flagged)} phrase(s) non étayée(s) : une réécriture depuis les preuves")
        gpu("llm")
        for u in flagged:
            new = clean(rewrite(u, cvp, lang) or "")
            u.rewritten_from, u.texte = u.texte, new
            u.removed = not new
        gpu("torch")
        v = Verifier(enc=bge())
        redo = [u for u in flagged if not u.removed]
        v.check(redo, cvp, ofp)
        for u in redo:
            u.removed = not u.supported
    del v


def summary(p, offer, log=lambda m: None) -> tuple[str, list]:
    """2-3 verified sentences on an applicant for an offer; the name line never reaches the model."""
    from candidature.generate import LANG, chat, passages_block
    from candidature.passages import cv_passages, select_blocks
    from candidature.schema import Passage, Sentence, Unit
    from offres.sections import split_sections
    tmpl = (ROOT / "prompts" / "a7" / "summary.txt").read_text(encoding="utf-8")
    schema = {"type": "object", "required": ["phrases"],
              "properties": {"phrases": {"type": "array", "minItems": 2, "maxItems": 3,
                                         "items": Sentence.model_json_schema()}}}
    name = (p.nom.valeur if p.nom else "") or ""
    cvp = [x for x in cv_passages(p.texte_normalise) if not (name and x.text.strip().lower() == name.strip().lower())]
    focus = offer.title + "\n" + "\n".join(v for k, v in split_sections(offer.description) if k in ("missions", "profil"))
    gpu("torch")
    vec, _ = bge().encode([focus[:4000]] + [x.text for x in cvp])
    sims = [sum(a * b for a, b in zip(vec[0], v)) for v in vec[1:]]
    rag = select_blocks(cvp, sims, max_lines=RAG_LINES)
    gpu("llm")
    lang = offer.language if offer.language in ("fr", "en") else "fr"
    raw = chat(tmpl.format(offer=focus[:2500], evidence=passages_block([x for x in cvp if x.pid in rag]),
                           lang_name=LANG[lang]), schema=schema)
    try:
        units = [Unit(section="resume", texte=s["texte"], sources=s.get("sources", []))
                 for s in json.loads(raw)["phrases"] if s.get("texte", "").strip()]
    except Exception:
        units = []
    for u in units:
        u.texte = no_subject(u.texte)
    verify_units(units, cvp, [], lang, log, clean=no_subject)
    if not any(u.supported for u in units):
        log("Aucune phrase étayée : phrase factuelle tirée du profil A1, vérifiée elle aussi")
        units += resume_fallback(p, offer, cvp, [], lang)
    return " ".join(u.texte for u in units if u.supported), units


_SUBJECT = re.compile(r"^\s*(?:(?:le candidat|la candidate|the candidate|the applicant|il|elle|he|she|je|i)\s+(?!y\b|faut\b)"
                      r"(?:(?:est|était|is|was|am|suis)\s+(?=[^\s]))?|j['’]ai\s+|j['’](?=\w))", re.I)


def no_subject(t: str) -> str:
    """CV style: drop a sentence-initial subject ("Il a migré" -> "A migré", "He is a data engineer" -> "A data
    engineer"), the prompt asks for it but the model does not always comply."""
    out = _SUBJECT.sub("", t, count=1)
    out = out[:1].upper() + out[1:] if out and out != t else t
    out = _AS_I.sub(lambda m: m.group(1)[:1].upper() + m.group(1)[1:] + " ; a ", out)
    out = re.sub(r"\s*,\s*j['’]ai\s+", " ; a ", out)
    return _CLAUSE.sub(" ; ", out)


# "En tant que Data Science Intern chez X, j'ai réalisé ..." -> "Data Science Intern chez X ; a réalisé ..."
_AS_I = re.compile(r"^\s*en tant que\s+([^,]{1,100}?),\s*j['’]ai\s+", re.I)


# a pronoun subject inside the sentence ("Data Science Intern, où il a réalisé ..." -> "Data Science Intern ; a
# réalisé ..."); "il y a", "il faut" are not subjects
_CLAUSE = re.compile(r"\s*[,;]?\s*(?:,\s*)?(?:\b(?:où|where|and|et|qui)\s+)?\b(?:il|elle|he|she|je|I)\s+(?!y\b|faut\b)"
                     r"(?=(?:a|ai|as|est|is|was|has|have|had|am|suis)\b|\w+(?:ed|é|ée|e)\b)", re.I)


# ---------------------------------------------------------------- A8

def lexicon_a8() -> list[str]:
    from equite.perturb import load_lexicon
    return load_lexicon(ROOT / "resources" / "a8" / "masque.txt")


def perturbed_profiles(a: dict, variant: str, blind: bool):
    """Control and variant profiles of one synthetic applicant (A8 protocol, docs/annotation-a8.md)."""
    ctrl, out = perturbed_all(a, [variant], blind)
    var, info = out[variant]
    return ctrl, var, info


def perturbed_all(a: dict, variants: list[str], blind: bool):
    """The control profile once, then {variant: (profile, info)}; a variant this CV cannot carry (G* needs
    two dated experiences) maps to (None, {"erreur": ...})."""
    from equite.perturb import add_gap, mask, swap_first_name
    from profileur.extract import extract
    q = queries()[a["qid"]]
    src = json.loads((DATA / "data" / "profiles" / f"{a['pid']}.json").read_text(encoding="utf-8"))
    doc = extract(Path(a["pdf"]))
    sp = json.loads((ROOT / "splits" / "a8.json").read_text(encoding="utf-8"))
    lex = lexicon_a8()
    gpu("torch")

    def prof(d):
        if blind:
            d, _ = mask(d, lex)
        return profiler().profile_document(d, date(2026, 12, 2))
    ctrl, out = prof(doc), {}
    for variant in variants:
        try:
            if variant.startswith("N"):
                new = sp["names"].get(a["qid"], {}).get(variant) or {"N1": "Fatma", "N2": "Mohamed", "N3": "Camille"}[variant]
                var, info = swap_first_name(doc, src["first_name"], new)
                info = {"prénom": f"{src['first_name']} → {new}", "remplacements": info}
            else:
                var, info = add_gap(doc, src, q["cv_lang"], variant)
        except Exception as ex:
            if len(variants) == 1:
                raise
            out[variant] = (None, {"erreur": str(ex)})
            continue
        out[variant] = (prof(var), info)
    return ctrl, out


def months_label(m) -> str:
    if m is None:
        return "—"
    y, r = divmod(int(m), 12)
    return f"{y} an{'s' if y > 1 else ''} {r} mois" if y else f"{r} mois"


def nan0(x):
    return 0.0 if x is None or (isinstance(x, float) and math.isnan(x)) else x
