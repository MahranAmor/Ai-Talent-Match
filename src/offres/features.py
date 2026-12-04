"""A3 fit features for one (candidate, offer) pair (spec 4.5). Each is readable on its own, so that
LightGBM's weights can be shown and a score explained.

semantic   : dense cosine (BGE-M3), sparse lexical score, BM25, cross-encoder score (computed by the
             caller, in batches, see scripts/a3_features.py)
skills     : the offer's skills found with A1's skill dictionary, compared with the candidate's skills
seniority  : level gap and years asked minus years of experience
company    : remote work as asked; sector and size are not in the LinkedIn offers
trajectory : JobHop transitions are not used (no offline copy), written down as a limit
"""
from __future__ import annotations

from types import SimpleNamespace

from profileur.entities import SkillDictionary, _key
from profileur.schema import CandidateProfile, Palier

from .level import LEVELS, candidate_level, offer_level, years_asked
from .schema import JobOffer
from .sections import split_sections

FEATURES = ["cos_dense", "cos_title", "sparse", "bm25", "rerank",
            "skill_cov", "skill_cov_req", "skill_cov_demo", "n_skill_match", "n_skill_missing_req",
            "level_gap", "level_abs", "years_gap", "student_vs_job"]


def profile_skill_keys(p: CandidateProfile) -> dict[str, Palier]:
    out: dict[str, Palier] = {}
    order = {Palier.DEMONTRE: 0, Palier.PRATIQUE: 1, Palier.DECLARE: 2}
    for s in p.competences:
        for name in {s.esco_libelle, s.libelle_brut} - {None}:
            k = _key(name)
            if k not in out or order[s.palier] < order[out[k]]:
                out[k] = s.palier
    return out


def offer_skill_keys(d: SkillDictionary, text: str) -> set[str]:
    doc = SimpleNamespace(text=text, lines=[SimpleNamespace(start=0)])
    return {_key(e.value["label"]) for e in d.find(doc)} | {_key(e.text) for e in d.find(doc)}


def skill_features(d: SkillDictionary, p: CandidateProfile, o: JobOffer) -> dict[str, float]:
    mine = profile_skill_keys(p)
    secs = dict(split_sections(o.description))
    asked = offer_skill_keys(d, o.title + "\n" + o.description)
    required = offer_skill_keys(d, secs.get("profil", "")) or asked
    hit, hit_req = asked & set(mine), required & set(mine)
    demo = {k for k in hit if mine[k] in (Palier.DEMONTRE, Palier.PRATIQUE)}
    return {"skill_cov": len(hit) / len(asked) if asked else 0.0,
            "skill_cov_req": len(hit_req) / len(required) if required else 0.0,
            "skill_cov_demo": len(demo) / len(asked) if asked else 0.0,
            "n_skill_match": float(len(hit)),
            "n_skill_missing_req": float(len(required - set(mine)))}


def skill_gaps(d: SkillDictionary, p: CandidateProfile, o: JobOffer) -> tuple[list[str], list[str]]:
    """The A3 explanation of the skills part, readable: (offer skills the candidate has, skills the
    offer's profile section asks for that the CV does not show). One entry per dictionary label."""
    mine = set(profile_skill_keys(p))

    def labels(text: str) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for e in d.find(SimpleNamespace(text=text, lines=[SimpleNamespace(start=0)])):
            out.setdefault(e.value["label"], set()).update({_key(e.value["label"]), _key(e.text)})
        return out
    asked = labels(o.title + "\n" + o.description)
    required = labels(dict(split_sections(o.description)).get("profil", "")) or asked
    return (sorted(lab for lab, ks in asked.items() if ks & mine),
            sorted(lab for lab, ks in required.items() if not ks & mine))


def level_features(p: CandidateProfile, o: JobOffer, student: bool) -> dict[str, float]:
    want = candidate_level(p.mois_experience_total, student)
    have = offer_level(o)
    y = years_asked(o.description)
    return {"level_gap": float(LEVELS.index(have) - LEVELS.index(want)),
            "level_abs": float(abs(LEVELS.index(have) - LEVELS.index(want))),
            "years_gap": float(y - (p.mois_experience_total or 0) / 12) if y is not None else float("nan"),
            "student_vs_job": float(student and have != "stage")}
