"""Job level of an offer and of a candidate, and a level-aware rerank of the retrieved offers.

Embeddings do not tell a junior offer from a senior one with the same skills, so A2 compares levels
explicitly. The offer rules are those of docs/annotation-a2.md, written down once from the guideline
(they were not fitted to the grades).
"""
from __future__ import annotations

import re

from offres.importer import INTERN, fold
from offres.schema import JobOffer

LEVELS = ["stage", "junior", "mid", "senior"]
SENIOR = re.compile(r"\b(senior|sr|lead|principal|architecte?|manager|head|directeur|director|chef de projet|expert)\b")
JUNIOR = re.compile(r"\b(junior|jr|debutant|jeune diplome|graduate|entry.level)\b")
MID = re.compile(r"\b(confirme|experimente|medior)\b")
NUM = r"(\d{1,2})"
YEARS = re.compile(
    rf"(?:{NUM}\s*(?:\+|a\s*\d{{1,2}}|-\s*\d{{1,2}}|ou plus|or more)?\s*(?:ans|annees|an|years?|yrs)\b[^.\n]{{0,40}}?(?:experience|d.experience))"
    rf"|(?:(?:experience|expérience)[^.\n]{{0,30}}?(?:minimum|min\.?|au moins|at least|de)\s*{NUM}\s*(?:\+\s*)?(?:ans|annees|years?))")


def years_asked(text: str) -> int | None:
    found = [int(a or b) for a, b in YEARS.findall(fold(text))]
    found = [y for y in found if 0 <= y <= 15]
    return min(found) if found else None


def offer_level(o: JobOffer) -> str:
    title = fold(o.title)
    if o.contract == "STAGE" or INTERN.search(title):
        return "stage"
    if SENIOR.search(title):
        return "senior"
    if JUNIOR.search(title):
        return "junior"
    y = years_asked(o.description)
    if y is not None:
        return "junior" if y <= 2 else "mid" if y < 5 else "senior"
    if MID.search(title):
        return "mid"
    return "junior" if (o.seniority or "") in {"Entry level", "Associate"} else "mid"


def candidate_level(months: int | None, student: bool) -> str:
    """Months of work outside internships (A1's mois_experience_total). The thresholds (2.5 and 8 years)
    were set on the dev profiles only: their junior/mid/senior groups sit at 15-28, 64-76 and 112+ months."""
    if student:
        return "stage"
    m = months or 0
    return "junior" if m < 30 else "mid" if m < 96 else "senior"


def rerank(ranked: list[tuple[str, float]], levels: dict[str, str], want: str, penalty: float = 0.5,
           k: int = 50) -> list[tuple[str, float]]:
    """Keep the retrieval order inside a level, push other levels down: the score is 1/(rank+60) (RRF
    scale) times penalty**distance between levels. Nothing is dropped below k."""
    w = LEVELS.index(want)
    out = [(oid, penalty ** abs(LEVELS.index(levels.get(oid, "mid")) - w) / (r + 60)) for r, (oid, _) in enumerate(ranked)]
    return sorted(out, key=lambda x: -x[1])[:k]
