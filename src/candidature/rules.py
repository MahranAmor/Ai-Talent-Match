"""A deterministic check that runs beside the NLI verifier (dev finding, 2026-12-03).

On the dev labels many unsupported units are a true fact plus a level word the CV never uses
("expertise", "passionné", "strong background", "ensuring"). The NLI model accepts most of them
because the rest of the sentence is entailed. The qualifier rule flags a unit that uses such a word
when the CV does not. Dev: precision 0.97, recall 0.43 on 229 graded units.

A second rule (a technology named in the unit but absent from the CV) was tried and dropped: recall
0.09 at precision 0.5, mostly broken by translation ("tests d'intrusion" / "penetration testing").
"""
from __future__ import annotations

import re
from profileur.entities import _fold

QUALIFIERS = [
    # French
    "expertise", "expert", "experte", "passionne", "passionnee", "rigoureux", "rigoureuse", "rigueur",
    "solide", "solides", "approfondi", "approfondie", "haute qualite", "maitrise", "forte experience",
    "esprit d'equipe", "innovant", "innovante", "robuste", "garantissant",
    # English
    "expertise", "expert", "passionate", "rigorous", "strong background", "strong experience", "solid",
    "extensive", "proficient", "proficiency", "adept", "team player", "seamless", "seamlessly", "robust",
    "ensuring", "high-quality", "high quality", "innovative", "valuable asset", "honed",
]


def _has(folded: str, phrase: str) -> bool:
    return re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", folded) is not None


def qualifier_flags(unit: str, cv_text: str) -> list[str]:
    u, cv = _fold(unit), _fold(cv_text)
    return sorted({q for q in QUALIFIERS if _has(u, q) and not _has(cv, q)})
