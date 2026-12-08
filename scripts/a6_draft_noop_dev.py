"""Why the A6 rewrite can leave a drafted offer unchanged: drafts invented briefs (dev only, no test data)
and prints, for each flagged sentence, the agentic terms, the proposal and why it was kept or refused.

  python scripts/a6_draft_noop_dev.py [dev-3 dev-4 ...]     # all briefs when none is named
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from profileur.entities import _key  # noqa: E402
from service import engine  # noqa: E402

BRIEFS = [
    {"offer_id": "dev-1", "language": "fr", "title": "Data Scientist", "contract": "STAGE", "city": "Sfax",
     "remote": "hybride", "seniority": "stage", "skills": ["Python", "machine learning", "SQL", "pandas", "scikit-learn"],
     "description": ""},
    {"offer_id": "dev-2", "language": "en", "title": "Backend Engineer", "contract": "CDI", "city": "Tunis",
     "remote": "hybride", "seniority": "entry level", "skills": ["Java", "Spring Boot", "PostgreSQL", "Docker", "Kafka"],
     "description": ""},
    # closer to Adam's test brief (PFE Data Scientist, Sfax, 6 facts): invented, dev only
    {"offer_id": "dev-3", "language": "fr", "title": "PFE Data Scientist", "contract": "STAGE", "city": "Sfax",
     "remote": "sur_site", "seniority": "stage", "skills": ["Python", "machine learning", "deep learning"],
     "description": ""},
    {"offer_id": "dev-4", "language": "fr", "title": "PFE Data Scientist", "contract": "STAGE", "city": "Sfax",
     "remote": "hybride", "seniority": "stage", "skills": ["Python", "TensorFlow", "SQL"],
     "description": "Stage de fin d'études de 6 mois. Vous développerez des modèles de prévision de la demande "
                    "et un tableau de bord. Nous cherchons un profil autonome, rigoureux et ambitieux, capable "
                    "de relever des défis techniques dans un environnement exigeant."},
    {"offer_id": "dev-5", "language": "en", "title": "Data Science Intern", "contract": "STAGE", "city": "Sfax",
     "remote": "sur_site", "seniority": "internship", "skills": ["Python", "PyTorch", "computer vision"],
     "description": "Six-month final-year internship. You will build defect detection models for our production "
                    "line. We want a driven, self-reliant and competitive candidate who thrives under pressure."},
]


def main():
    out = []
    pick = set(sys.argv[1:])
    for b in BRIEFS:
        if pick and b["offer_id"] not in pick:
            continue
        b = dict(b, skills=[{"text": s, "keys": [_key(s)]} for s in b["skills"]])
        rec = engine.draft_offer(b)
        print("=" * 80, "\n", b["title"], json.dumps(rec["summary"], ensure_ascii=False))
        for it in rec["items"]:
            print(" -", it["terms"], "| accepted:", it.get("accepted"), it.get("reasons"))
            print("   ", it["original"][:160])
            print("   ", (it["proposal"] or "")[:160], "| p_fwd", it.get("p_fwd"), "| after", it.get("terms_after"))
        out.append({"brief": b["title"], "summary": rec["summary"], "items": rec["items"], "text": rec["text"]})
    (engine.DATA / "a6" / ("draft_noop_dev.json" if not pick else "draft_noop_dev_" + "_".join(sorted(pick)) + ".json")).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
