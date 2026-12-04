"""Print applications for grading: the CV, the offer, then the numbered units (blind to the NLI flag).

  python scripts/a4_dump.py data/a4/runs/dev/rag_schema_s42 [--ids D-QP002-1 ...] [--no-cv] [--nli]

Labels go to data/a4/labels_<set>.json as {"<run>/<app_id>": "SUFS..."}: one letter per unit in order,
"-" for a removed unit (docs/annotation-a4.md).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.schema import Application  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--no-cv", action="store_true")
    ap.add_argument("--nli", action="store_true", help="show the verifier's score (not for grading)")
    a = ap.parse_args()
    jobs = {j["app_id"]: j for j in json.loads((DATA / "a4" / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    for f in sorted(a.run.glob("*.json")):
        if a.ids and f.stem not in a.ids:
            continue
        app, job = Application.model_validate_json(f.read_text(encoding="utf-8")), jobs[f.stem]
        print(f"\n######## {a.run.name}/{f.stem}  lang={app.lang} parse_ok={app.parse_ok}")
        if not a.no_cv:
            print("=== CV\n" + job["cv_text"].strip())
            print("=== OFFER\n" + job["offer_text"].strip()[:2500])
        print("=== UNITS")
        for i, u in enumerate(app.units):
            extra = f" [p={u.p_entail} ev={u.evidence}]" if a.nli else ""
            gone = " (REMOVED)" if u.removed else ""
            print(f"{i:2d} {u.section[:3]}{u.group}{gone}{extra} | {u.texte}")


if __name__ == "__main__":
    main()
