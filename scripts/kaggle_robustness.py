"""Robustness test on public CVs never seen by the project (Kaggle "Resume Dataset", snehaanbhawal,
LiveCareer resumes, 24 job categories, English). Nothing is tuned on it: the frozen app runs as is.

Sample: N CVs per category (seed 2026). Per CV: A1 profile (status, latency, jobs, skills, ESCO/ISCO of
the latest job), A2 top 5 offers, A3 scores. With --letters K: A4 application for the best offer of the
first K CVs (units kept / removed / rewritten).

Output: data/external/kaggle_robustness.json (gitignored). Data stays under data/, never committed.

  python scripts/kaggle_robustness.py [--per-cat 4] [--letters 12]
"""
import json
import random
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from service import engine  # noqa: E402
from profileur.profile import ProfileError  # noqa: E402

ROOT = engine.DATA / "external" / "kaggle_resumes" / "data" / "data"
OUT = engine.DATA / "external" / "kaggle_robustness.json"


def arg(name, default):
    return int(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def main():
    per_cat, letters = arg("--per-cat", 4), arg("--letters", 12)
    rng = random.Random(2026)
    sample = []
    for cat in sorted(p.name for p in ROOT.iterdir() if p.is_dir()):
        files = sorted((ROOT / cat).glob("*.pdf"))
        sample += [(cat, f) for f in rng.sample(files, min(per_cat, len(files)))]
    rng.shuffle(sample)
    c = engine.corpus()
    out = []
    for i, (cat, f) in enumerate(sample):
        rec = {"category": cat, "file": f.name}
        t = time.time()
        try:
            p = engine.profile_pdf(str(f))
            rec["a1_seconds"] = round(time.time() - t, 1)
            student = any(e.en_cours for e in p.formations) or not p.mois_experience_total
            rec.update(status="ok", student=student, months=p.mois_experience_total,
                       n_jobs=len(p.experiences), n_formations=len(p.formations), n_skills=len(p.competences),
                       n_skills_esco=sum(1 for s in p.competences if s.esco_libelle),
                       jobs=[{"title": e.intitule.valeur, "esco": e.intitule_normalise, "isco": e.code_isco}
                             for e in p.experiences][:4])
            t2 = time.time()
            hits = engine.search(p, student, k=5)
            offers = [c.byid[oid] for oid, _ in hits]
            sc = engine.score([p], [student], offers) if offers else []
            rec["a2a3_seconds"] = round(time.time() - t2, 1)
            rec["offers"] = [{"title": o.title, "company": o.company, "score": round(s["score"], 3),
                              "pct": engine.fit_percent(s["score"])} for o, s in zip(offers, sc)]
            if len(out) < 10_000 and sum(1 for r in out if "units" in r) < letters and offers:
                t3 = time.time()
                best = max(zip(offers, sc), key=lambda x: x[1]["score"])[0]
                app, text, _ = engine.application(p, best, "en")
                rec["a4_seconds"] = round(time.time() - t3, 1)
                rec["letter_offer"] = best.title
                rec["units"] = [{"section": u.section, "texte": u.texte, "removed": u.removed,
                                 "fallback": u.group == -1, "rewritten": u.rewritten_from is not None}
                                for u in app.units]
        except ProfileError as e:
            rec.update(status=e.status.value, a1_seconds=round(time.time() - t, 1))
        except Exception as e:  # keep going: the point is to see every failure
            rec.update(status="error", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-800:])
        out.append(rec)
        print(f"{i + 1}/{len(sample)} {cat:22s} {rec['status']:24s} {rec.get('a1_seconds', '')}s", flush=True)
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
