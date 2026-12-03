"""A2 reference queries: the 100 synthetic profiles -> A1 profile (real pipeline) -> query + filters.

One CV per profile, French or English alternately; 30 dev / 70 test queries, stratified by domain.
Writes data/offers/eval/queries.json. The test queries are scored once, at the end (spec 9.4).
"""
import csv
import json
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA, load  # noqa: E402
from offres.query import profile_query  # noqa: E402
from profileur.profile import Profiler  # noqa: E402

COUNTRY = {"TN": "Tunisia", "FR": "France"}
OTHER_CONTRACTS = ["CDI", "CDD", "ALTERNANCE", "FREELANCE", "AUTRE"]


def main():
    manifest = {r["id"]: r for r in csv.DictReader((DATA / "output" / "manifest.csv").open(encoding="utf-8"))}
    profiles = [load(f) for f in sorted((DATA / "data" / "profiles").glob("*.json"))]
    by_domain = defaultdict(list)
    for p in profiles:
        by_domain[p["domain"]].append(p["id"])
    rng = random.Random(2026)
    dev = set()
    for ids in by_domain.values():
        rng.shuffle(ids)
        dev.update(ids[:round(len(ids) * 0.3)])
    profiler = Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")
    out = []
    keep = DATA / "offers" / "eval" / "profiles"  # the A1 profiles, to try query variants without re-profiling
    keep.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(profiles):
        lang = "en" if i % 2 == 0 else "fr"
        prof = profiler.profile(DATA / manifest[p["id"]][f"{lang}_path"], date(2026, 12, 2))
        (keep / f"Q{p['id']}.json").write_text(prof.model_dump_json(), encoding="utf-8")
        filters = {"countries": [COUNTRY[p["country"]]] if p["country"] in COUNTRY else [],
                   "contracts": ["STAGE"] if p["seniority"] == "student" else OTHER_CONTRACTS}
        out.append({"qid": f"Q{p['id']}", "profile_id": p["id"], "split": "dev" if p["id"] in dev else "test",
                    "cv_lang": lang, "domain": p["domain"], "seniority": p["seniority"],
                    "headline": p["headline"]["en"], "query": profile_query(prof), "filters": filters,
                    "experience_months": prof.mois_experience_total})
        print(out[-1]["qid"], out[-1]["split"], lang, out[-1]["query"][:90].replace("\n", " | "), flush=True)
    dst = DATA / "offers" / "eval" / "queries.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps({"description": "A2 reference queries built by A1 from the synthetic CVs (invented people). "
                                              "Filters: profile country; internships for students, other contracts otherwise.",
                               "queries": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(out), "queries;", sum(q["split"] == "dev" for q in out), "dev")


if __name__ == "__main__":
    main()
