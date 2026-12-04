"""Evidence passages: the CV and the offer cut into short pieces with ids, and sentence splitting.

CV lines wrapped by the PDF layout are joined back (a line that does not end a sentence, followed by
one starting in lower case or with a digit). Contact lines (e-mail, phone) are left out: they are
never evidence and the generator does not need them.
"""
from __future__ import annotations

import re

from profileur.schema import CandidateProfile

from .schema import Passage

CONTACT = re.compile(r"@|\+\d{3}|\b\d{2} \d{3} \d{3}\b|linkedin\.com|github\.com", re.I)
END = (".", ";", ":", "!", "?")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ0-9«\"(])")


_YEAR = re.compile(r"\b(19|20)\d{2}\b|aujourd|present|présent|en cours", re.I)
SECTION = re.compile(r"^(formation|éducation|education|parcours|expériences?|experiences?|professional|projets?|projects?|"
                     r"compétences|skills|technical|certifications?|langues|languages|bénévolat|volunteer|distinctions|"
                     r"awards|prix|centres? d'intérêt|interests|publications|activités|associati|vie associative|"
                     r"loisirs|références|summary|profil|about)", re.I)
JOIN_START = tuple("%),;:.")


NOT_SECTION = re.compile(r"^projets? (personnel|académique|universitaire|scolaire|de fin|d'équipe|en équipe)|"
                         r"^(personal|academic|university|team) project", re.I)


def is_section(line: str) -> bool:
    return len(line) <= 45 and not NOT_SECTION.match(line) and not any(c.isdigit() for c in line) and not line.endswith(END) and bool(SECTION.match(line))


def is_heading(line: str) -> bool:
    """An entry heading: an employer, school or project line carrying dates."""
    return len(line) <= 160 and not line.endswith(".") and bool(_YEAR.search(line[-40:]))


def cv_passages(text: str) -> list[Passage]:
    """CV lines, wrapped lines joined back, each tagged with its block (a section title or a dated heading
    opens one) and the block's heading."""
    lines: list[str] = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or CONTACT.search(line):
            continue
        wrapped = lines and not lines[-1].endswith(END) and len(lines[-1]) > 40 and (
            line[0].islower() or line[0].isdigit())
        if lines and (wrapped or line.startswith(JOIN_START)):
            lines[-1] += ("" if line.startswith(JOIN_START) else " ") + line
        else:
            lines.append(line)
    out, block, ctx = [], 0, ""
    for i, line in enumerate(lines):
        if i and is_section(line):
            block, ctx = block + 1, ""
        elif i and is_heading(line):
            block, ctx = block + 1, line
        out.append(Passage(pid=f"P{i + 1}", text=line, source="cv", block=block, ctx=ctx))
    return out


def select_blocks(ps: list[Passage], sims: list[float], max_lines: int = 24) -> list[str]:
    """RAG selection: whole CV blocks, best first by their best line's similarity to the offer, until
    max_lines; the first block (name, headline, objective) is always in. Returned in CV order."""
    blocks: dict[int, list[int]] = {}
    for i, p in enumerate(ps):
        blocks.setdefault(p.block, []).append(i)
    keep, n = {ps[0].block} if ps else set(), len(blocks.get(ps[0].block, [])) if ps else 0
    for b in sorted(blocks, key=lambda b: -max(sims[i] for i in blocks[b])):
        if b in keep or n + len(blocks[b]) > max_lines:
            continue
        keep.add(b)
        n += len(blocks[b])
    return [p.pid for p in ps if p.block in keep]


def offer_passages(title: str, company: str, description: str) -> list[Passage]:
    lines = [f"{title} — {company}"] + [" ".join(x.split()) for x in description.splitlines()]
    out = []
    for line in lines:
        out += [s for s in split_sentences(line) if len(s) > 3]
    return [Passage(pid=f"O{i + 1}", text=t, source="offre") for i, t in enumerate(out)]


def split_sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    return [s.strip() for s in _SENT.split(text) if s.strip()] if text else []


def profile_digest(p: CandidateProfile) -> str:
    """The A1 structured profile as text, without the CV wording: the 'no evidence' condition."""
    lines = []
    for e in p.experiences:
        t = e.intitule.valeur if e.intitule else "?"
        emp = e.employeur.valeur if e.employeur else "?"
        d0 = e.debut.valeur if e.debut else "?"
        d1 = "en cours" if e.en_cours else (e.fin.valeur if e.fin else "?")
        lines.append(f"- {t} chez {emp} ({d0} -> {d1}){' [stage]' if e.est_stage else ''}")
    for f in p.formations:
        lines.append(f"- Formation : {f.diplome.valeur if f.diplome else '?'}, "
                     f"{f.etablissement.valeur if f.etablissement else '?'}")
    skills = sorted({s.esco_libelle or s.libelle_brut for s in p.competences})
    lines.append("- Compétences : " + ", ".join(skills))
    langs = [f"{x.langue.valeur} ({x.niveau.valeur if x.niveau else '?'})" for x in p.langues if x.langue]
    if langs:
        lines.append("- Langues : " + ", ".join(langs))
    if p.mois_experience_total is not None:
        lines.append(f"- Expérience totale : {p.mois_experience_total} mois")
    return "\n".join(lines)
