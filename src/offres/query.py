"""A1 CandidateProfile -> search text for A2. Only job content is used: no name, contact or city
(the city goes to the filters, where the candidate chooses it)."""
from __future__ import annotations

from profileur.schema import CandidateProfile, Palier

TIER = {Palier.DEMONTRE: 0, Palier.PRATIQUE: 1, Palier.DECLARE: 2}


def profile_query(p: CandidateProfile, max_skills: int = 20) -> str:
    titles = []
    for e in sorted(p.experiences, key=lambda e: (not e.en_cours, -(e.debut.valeur.toordinal() if e.debut else 0)))[:3]:
        t = e.intitule_normalise or e.intitule.valeur
        if t not in titles:
            titles.append(t)
    skills = []
    for s in sorted(p.competences, key=lambda s: (TIER[s.palier], -(s.mois_experience or 0))):
        name = s.esco_libelle or s.libelle_brut
        if name.lower() not in {x.lower() for x in skills}:
            skills.append(name)
    degree = p.formations[0].diplome.valeur if p.formations else None
    parts = []
    if titles:
        parts.append("Postes : " + "; ".join(titles))
    if degree:
        parts.append("Formation : " + degree)
    if skills:
        parts.append("Compétences : " + ", ".join(skills[:max_skills]))
    return "\n".join(parts)
