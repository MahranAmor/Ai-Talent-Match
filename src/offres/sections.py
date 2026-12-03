"""Offer -> semantic sections (spec 5.2): entreprise, missions, profil, conditions.

A line opens a section when it is heading-shaped (short, no final full stop) and contains a cue
of that section; other lines stay in the current section. Text before the first heading is
"autre" (often the company pitch or the job summary). Each chunk starts with a header line
"<title> — <company>" so that it can be read, and embedded, on its own.
"""
from __future__ import annotations

import re

from .importer import fold
from .schema import Chunk, JobOffer

CUES = {  # folded, matched as whole words or phrases
    "entreprise": ["a propos de", "about us", "about the company", "qui sommes nous", "nous sommes", "who we are",
                   "our company", "notre entreprise", "l entreprise", "company description", "presentation",
                   "our culture", "our values", "nos valeurs", "about"],
    "missions": ["mission", "missions", "responsibilities", "responsabilites", "your role", "the role", "about the role",
                 "role", "what you ll do", "what you will do", "job description", "description du poste",
                 "description", "vos taches", "taches", "activites principales", "vous aurez la charge", "vos challenges",
                 "your mission", "key accountabilities", "le poste", "poste", "context", "contexte", "the job", "duties"],
    "profil": ["profil", "profile", "requirements", "required", "qualifications", "competences", "skills",
               "who you are", "what we re looking for", "what we are looking for", "what we expect", "nice to have",
               "experience requise", "formation", "education", "must have", "you have", "vous avez", "prerequis",
               "qualites", "tech stack", "stack technique", "environnement technique"],
    "conditions": ["benefits", "avantages", "what we offer", "nous offrons", "nous vous offrons", "ce que nous offrons",
                   "conditions", "remuneration", "salaire", "salary", "why join", "pourquoi nous rejoindre", "perks",
                   "modalites", "type de contrat", "localisation", "location", "working conditions", "compensation",
                   "additional information", "informations complementaires", "process", "processus de recrutement"],
}
_PATTERNS = {sec: re.compile(r"\b(" + "|".join(re.escape(c).replace(r"\ ", r"\s+") for c in sorted(cs, key=len, reverse=True))
                             + r")\b") for sec, cs in CUES.items()}
ORDER = ["conditions", "profil", "missions", "entreprise"]  # "profil du poste" -> profil; "about the role" -> missions


def heading_section(line: str) -> str | None:
    s = line.strip()
    if not s or len(s) > 70 or len(s.split()) > 8 or s.endswith((".", ",", ";")):
        return None
    f = re.sub(r"[^a-z0-9 ]", " ", fold(s))
    if re.search(r"\babout the role\b|\babout the job\b", f):
        return "missions"
    hits = [sec for sec in ORDER if _PATTERNS[sec].search(f)]
    return hits[0] if hits else None


def split_sections(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, list[str]]] = [("autre", [])]
    for line in text.split("\n"):
        sec = heading_section(line)
        if sec and sec != out[-1][0]:
            out.append((sec, [line.strip()]))
        else:
            out[-1][1].append(line.strip())
    merged: dict[str, list[str]] = {}
    for sec, lines in out:  # a section met twice ("Profil" then "Soft skills") is one chunk
        body = "\n".join(l for l in lines if l)
        if body:
            merged.setdefault(sec, []).append(body)
    return [(sec, "\n".join(parts)) for sec, parts in merged.items()]


def chunk_offer(o: JobOffer, max_chars: int = 2500) -> list[Chunk]:
    header = f"{o.title} — {o.company}" + (f" ({o.city})" if o.city else "")
    chunks = []
    for sec, body in split_sections(o.description):
        pieces = [body] if len(body) <= max_chars else _by_paragraph(body, max_chars)
        for p in pieces:
            chunks.append(Chunk(chunk_id=f"{o.offer_id}#{len(chunks)}", offer_id=o.offer_id, section=sec,
                                text=f"{header}\n[{sec}]\n{p}"))
    return chunks


def _by_paragraph(body: str, max_chars: int) -> list[str]:
    out, cur = [], ""
    for line in body.split("\n"):
        if cur and len(cur) + len(line) + 1 > max_chars:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line
    return out + ([cur] if cur else [])
