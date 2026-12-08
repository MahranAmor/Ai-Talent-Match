"""Adam's review, point 5 and next step 2: the candidate side on the REAL DEV CVs only (splits/real.json
"dev", R01-R05). The real test sets (R06-R18 spent, R19-R20 test2 unopened) are not read.

Per CV: A1 profile, each job title with its ESCO occupation and ISCO code, the A2 top offers, the A3
score, and the A4 application for the top offer (letter units kept/removed). Output is personal data:
data/real_dev_check_<TAG>.json, gitignored, never quoted in reports that go to git.

  python scripts/real_dev_check.py TAG [--no-letter]
"""
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from service import engine  # noqa: E402


def main():
    tag = sys.argv[1]
    letters = "--no-letter" not in sys.argv
    dev = set(json.loads((engine.ROOT / "splits" / "real.json").read_text(encoding="utf-8"))["dev"])
    rows = [r for r in csv.DictReader((engine.DATA / "incoming" / "sources.csv").open(encoding="utf-8")) if r["person"] in dev]
    out = []
    for r in rows:
        t = time.time()
        p = engine.profile_pdf(str(engine.DATA / "incoming" / r["file"]))
        student = any(e.en_cours for e in p.formations) or not p.mois_experience_total
        rec = {"file": r["file"], "person": r["person"], "lang": r["language"], "student": student,
               "months": p.mois_experience_total, "intern_months": p.mois_stage_total,
               "jobs": [{"title": e.intitule.valeur, "esco": e.intitule_normalise, "isco": e.code_isco,
                         "stage": e.est_stage, "employer": e.employeur.valeur if e.employeur else None} for e in p.experiences],
               "skills": [s.esco_libelle or s.libelle_brut for s in p.competences][:40]}
        hits = engine.search(p, student, k=5)
        c = engine.corpus()
        offers = [c.byid[oid] for oid, _ in hits]
        sc = engine.score([p], [student], offers)
        rec["offers"] = [{"id": o.offer_id, "title": o.title, "company": o.company, "score": round(s["score"], 3),
                          "pct": engine.fit_percent(s["score"])} for o, s in zip(offers, sc)]
        if letters and offers:
            best = max(zip(offers, sc), key=lambda x: x[1]["score"])[0]
            app, text, _ = engine.application(p, best, r["language"])
            rec["letter_offer"] = best.offer_id
            rec["letter"] = text
            rec["units"] = [{"section": u.section, "texte": u.texte, "removed": u.removed, "sources": u.sources,
                             "fallback": u.group == -1, "rewritten": u.rewritten_from is not None} for u in app.units]
        rec["seconds"] = round(time.time() - t, 1)
        out.append(rec)
        print(r["person"], r["file"], len(rec["jobs"]), "jobs,", rec["seconds"], "s", flush=True)
        (engine.DATA / f"real_dev_check_{tag}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
