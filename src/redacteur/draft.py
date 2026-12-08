"""A6 draft (spec 1.2): a short recruiter brief → a structured offer, then the rewrite step on it.

The brief is built deterministically from an offer's metadata (docs/annotation-a6.md): title,
contract, city, work mode, seniority and up to 5 skills found in its text. The drafting model never
sees the original offer. `facts()` checks that every brief fact is still in the draft.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from candidature.generate import LANG, chat
from profileur.entities import _key

from .genre import inclusive
from .lexicon import fold

PROMPT = Path(__file__).resolve().parents[2] / "prompts" / "a6" / "draft.txt"
SCHEMA = {"type": "object", "required": ["accroche", "missions", "profil", "conditions"],
          "properties": {"accroche": {"type": "string"},
                         "missions": {"type": "array", "items": {"type": "string"}},
                         "profil": {"type": "array", "items": {"type": "string"}},
                         "conditions": {"type": "array", "items": {"type": "string"}}}}

CONTRACT = {"fr": {"CDI": "CDI", "CDD": "CDD", "STAGE": "stage", "FREELANCE": "freelance"},
            "en": {"CDI": "permanent contract", "CDD": "fixed-term contract", "STAGE": "internship",
                   "FREELANCE": "freelance"}}
# any of these in the draft counts as the contract being stated
CONTRACT_OK = {"CDI": ["cdi", "permanent", "indetermin"], "CDD": ["cdd", "fixed-term", "fixed term", "determin"],
               "STAGE": ["stage", "intern", "stagiaire"], "FREELANCE": ["freelance", "independant", "contractor"]}
REMOTE = {"fr": {"sur_site": "sur site", "hybride": "hybride", "teletravail": "télétravail"},
          "en": {"sur_site": "on-site", "hybride": "hybrid", "teletravail": "remote"}}
SENIORITY = {"fr": {"Internship": "stage", "Entry level": "débutant", "Associate": "junior à confirmé",
                    "Mid-Senior level": "confirmé à senior", "Director": "direction", "Executive": "direction"},
             "en": {"Internship": "internship", "Entry level": "entry level", "Associate": "associate",
                    "Mid-Senior level": "mid-senior level", "Director": "director", "Executive": "executive"}}
HEAD = {"fr": ("Vos missions", "Votre profil", "Conditions"), "en": ("Your missions", "Your profile", "Conditions")}


def title_core(title: str) -> str:
    """'Ingénieur DevOps (H/F)' → 'Ingénieur DevOps'. Other brackets, '[CDI]' and ' - ' tails are
    dropped only when what is left still names the job."""
    t = re.sub(r"\(\s*[HFMW]\s*/\s*[HFMW](\s*/\s*[DX])?\s*\)|\b[HFMW]\s*/\s*[HFMW](\s*/\s*[DX])?\b", " ", title)
    t = re.sub(r"\((e|s|es|ne)\)", "", t)
    short = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t).replace("–", "-").split(" - ")[0]
    if len(re.findall(r"\w{3,}", short)) >= 2:
        t = short
    return " ".join(t.split()).strip(" -,")


def brief(o: dict, skills) -> dict:
    lang = o["language"]
    seen, sk = set(), []
    from types import SimpleNamespace
    doc = SimpleNamespace(text=o["description"], lines=[SimpleNamespace(start=0)])
    for e in skills.find(doc):
        k = _key(e.text)
        if k in seen or len(k) < 2:
            continue
        if " " not in e.text.strip() and e.text.islower():      # "room", the verb "react": not a skill name
            continue
        seen.add(k)
        sk.append({"text": e.text, "keys": sorted({k, _key(e.value["label"])})})
        if len(sk) == 5:
            break
    return {"offer_id": o["offer_id"], "language": lang, "title": title_core(o["title"]),
            "contract": o["contract"] if o["contract"] in CONTRACT[lang] else None,
            "city": o["city"] or None, "remote": o["remote"],
            "seniority": SENIORITY[lang].get(o["seniority"]), "skills": sk}


def brief_text(b: dict) -> str:
    lang = b["language"]
    fr = lang == "fr"
    rows = [("Poste" if fr else "Role", b["title"])]
    if b["contract"]:
        rows.append(("Contrat" if fr else "Contract", CONTRACT[lang][b["contract"]]))
    if b["city"]:
        rows.append(("Lieu" if fr else "Location", b["city"]))
    rows.append(("Mode de travail" if fr else "Work mode", REMOTE[lang][b["remote"]]))
    if b["seniority"]:
        rows.append(("Niveau" if fr else "Level", b["seniority"]))
    if b["skills"]:
        rows.append(("Compétences" if fr else "Skills", ", ".join(s["text"] for s in b["skills"])))
    out = "\n".join(f"{k} : {v}" if fr else f"{k}: {v}" for k, v in rows)
    if (b.get("description") or "").strip():
        out += ("\n\nDescription du poste (écrite par le recruteur) :\n" if fr
                else "\n\nJob description (written by the recruiter):\n") + b["description"].strip()
    return out


# added to the instructions only when the recruiter wrote a description, so the brief-only prompt
# (the one scored on the A6 test) is unchanged
DESC_RULE = {
    "fr": ("- Le brief contient une description écrite par le recruteur : reprends-en tous les faits (missions, "
           "exigences, outils, diplômes, avantages, rémunération, durée), ils font partie du brief. N'en ajoute "
           "aucun autre. Tu peux dépasser 6 missions ou attentes si la description en donne plus, et mets dans "
           "« conditions » les avantages et la rémunération qu'elle cite.\n"),
    "en": ("- The brief contains a description written by the recruiter: keep every fact from it (missions, "
           "requirements, tools, degrees, benefits, pay, duration); they are part of the brief. Add no other. "
           "You may go beyond 6 missions or requirements if the description gives more, and put the benefits "
           "and pay it mentions in « conditions ».\n"),
}


def draft(b: dict, seed: int = 42) -> dict:
    q = PROMPT.read_text(encoding="utf-8").format(brief=brief_text(b), lang_name=LANG[b["language"]])
    if (b.get("description") or "").strip():
        q = q.replace("</consignes>", DESC_RULE["fr"] + "</consignes>")
    try:
        d = json.loads(chat(q, schema=SCHEMA, seed=seed))
        d = {k: d.get(k, "" if k == "accroche" else []) for k in SCHEMA["required"]}
    except Exception:
        d = {"accroche": "", "missions": [], "profil": [], "conditions": []}
    if b["language"] == "fr":        # the prompt asks for every gender; add the endings the model forgot
        d["accroche"] = inclusive(d["accroche"])[0]
        d = {**d, **{k: [inclusive(x)[0] for x in d[k]] for k in ("missions", "profil", "conditions")}}
    return d


def render(b: dict, d: dict) -> str:
    h = HEAD[b["language"]]
    out = [b["title"], "", " ".join(d["accroche"].split())]
    for head, key in zip(h, ["missions", "profil", "conditions"]):
        out += ["", head] + ["- " + " ".join(x.split()) for x in d[key] if x.strip()]
    return "\n".join(out)


def facts(b: dict, text: str, skills) -> list[dict]:
    """Each brief fact and whether the draft states it (title words, contract, city, skills)."""
    from offres.features import offer_skill_keys
    f = fold(text)
    out = []
    words = [w for w in re.findall(r"\w+", fold(b["title"])) if len(w) > 1]
    out.append({"fact": "title", "value": b["title"], "ok": all(w in f for w in words)})
    if b["contract"]:
        out.append({"fact": "contract", "value": b["contract"],
                    "ok": any(x in f for x in CONTRACT_OK[b["contract"]])})
    if b["city"]:
        out.append({"fact": "city", "value": b["city"], "ok": fold(b["city"]) in f})
    found = offer_skill_keys(skills, text)
    stems = {w[:5] for w in re.findall(r"\w+", f)}
    for s in b["skills"]:
        # exact skill, or every content word (3+ letters) as a 5-letter stem: "debug software" is in
        # "debugging software applications" (set on dev, before the test)
        content = [w[:5] for w in re.findall(r"\w+", fold(s["text"])) if len(w) >= 3]
        out.append({"fact": "skill", "value": s["text"],
                    "ok": bool(set(s["keys"]) & found) or _key(s["text"]) in " ".join(f.split())
                    or bool(content) and all(w in stems for w in content)})
    return out
