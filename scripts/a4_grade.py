"""Blind test grading (docs/annotation-a4.md): units of all graded conditions pooled per application,
deduplicated by text, shuffled, shown under neutral codes; the grader never sees the condition or the
NLI flag.

  python scripts/a4_grade.py sheet --from 0 --to 5      # print applications 0..4 of the graded list
  python scripts/a4_grade.py apply                       # grades -> data/a4/labels_test.json

Grades are appended by hand to data/a4/grades_test.json as {"<app_id>": {"<code>": "S|U|C|F"}}.
`apply` maps them back to every run: one letter per unit, "-" for a removed unit.
"""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.schema import Application  # noqa: E402

A4 = DATA / "a4"
RUNS = A4 / "runs" / "test"
SAMPLE = {"rag_schema+nli_s42": 100, "rag_schema_s42": 40, "cv_free_s42": 40, "rag_free_s42": 20, "profile_free_s42": 20}


def norm(t: str) -> str:
    return " ".join(t.split())


def code(app_id: str, text: str) -> str:
    return hashlib.sha1(f"{app_id}|{norm(text)}".encode()).hexdigest()[:5]


def graded() -> dict[str, list[tuple[str, Application]]]:
    """app_id -> [(run, application)] for the runs that are graded on that app."""
    ids = sorted(p.stem for p in (RUNS / "rag_schema+nli_s42").glob("*.json"))
    out: dict[str, list] = {i: [] for i in ids}
    for run, n in SAMPLE.items():
        for i in ids[:n]:
            out[i].append((run, Application.model_validate_json((RUNS / run / f"{i}.json").read_text(encoding="utf-8"))))
    return out


def sheet(lo: int, hi: int) -> None:
    jobs = {j["app_id"]: j for j in json.loads((A4 / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    g = graded()
    last_cv = None
    for app_id in list(g)[lo:hi]:
        job = jobs[app_id]
        texts = {}
        for _, app in g[app_id]:
            for u in app.units:
                if not u.removed and norm(u.texte):
                    texts[code(app_id, u.texte)] = norm(u.texte)
        items = sorted(texts.items())
        random.Random(app_id).shuffle(items)
        cv_key = app_id.rsplit("-", 1)[0]
        print(f"\n######## {app_id}  ({len(items)} units)")
        if cv_key != last_cv:
            print("=== CV\n" + job["cv_text"].strip())
            last_cv = cv_key
        else:
            print("=== CV: same as previous application")
        print("=== OFFER\n" + job["offer_text"].strip()[:1800])
        print("=== UNITS")
        for c, t in items:
            print(f"{c} | {t}")


def apply() -> None:
    grades = json.loads((A4 / "grades_test.json").read_text(encoding="utf-8"))
    labels, missing = {}, 0
    for app_id, runs in graded().items():
        if app_id not in grades:
            continue
        gr = grades[app_id]
        for run, app in runs:
            s = ""
            for u in app.units:
                if u.removed or not norm(u.texte):
                    s += "-"
                else:
                    c = gr.get(code(app_id, u.texte))
                    missing += c is None
                    s += c or "?"
            labels[f"{run}/{app_id}"] = s
    (A4 / "labels_test.json").write_text(json.dumps(labels, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(labels)} application labels written, {len(grades)} apps graded, {missing} units without a grade")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sheet", "apply"])
    ap.add_argument("--from", dest="lo", type=int, default=0)
    ap.add_argument("--to", dest="hi", type=int, default=5)
    a = ap.parse_args()
    sheet(a.lo, a.hi) if a.cmd == "sheet" else apply()


if __name__ == "__main__":
    main()
