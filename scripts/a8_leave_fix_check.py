"""Check of the A1 personal-leave filter (reports/a8.md, recommendation) on the A8 DEV CVs only.

The A8 test is spent: this script never reads or profiles its perturbed CVs.
  1. Regression: the 60 A7 applicants, unperturbed, give the same A1 profile as before the fix
     (the stored A8 controls), apart from the pipeline version string.
  2. Effect: for the 10 dev CVs, the variants G2 (« Congé parental ») and G3 (sabbatical) now give the
     same A2 query and the same A3 skill and level features as G1 (the same hole, not mentioned),
     on the 4 A7 dev offers; so their A7 score equals G1's exactly.

  python scripts/a8_leave_fix_check.py
"""
import csv
import json
import math
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a8_audit import OUT, offers_of, queries, split  # noqa: E402
from autolabel import DATA  # noqa: E402


def main() -> None:
    from equite.perturb import add_gap
    from offres.features import level_features, skill_features
    from offres.importer import load_corpus
    from offres.query import profile_query
    from profileur.entities import SkillDictionary
    from profileur.extract import extract
    from profileur.profile import Profiler
    from profileur.schema import CandidateProfile
    sp, q = split(), queries()
    man = {r["id"]: r for r in csv.DictReader((DATA / "output" / "manifest.csv").open(encoding="utf-8"))}
    prof = Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    oids = offers_of("dev")
    ref = date(2026, 12, 2)
    strip = lambda d: {k: v for k, v in d.items() if k != "version_pipeline"}  # noqa: E731

    changed = []
    for qid in sp["pool"]:
        pid, lang = q[qid]["profile_id"], q[qid]["cv_lang"]
        new = prof.profile_document(extract(DATA / man[pid][f"{lang}_path"]), ref).model_dump(mode="json")
        old = CandidateProfile.model_validate_json(
            (OUT / "profiles" / "plain" / f"{qid}__control.json").read_text(encoding="utf-8")).model_dump(mode="json")
        if strip(new) != strip(old):
            changed.append(qid)
    print(f"regression: {len(sp['pool']) - len(changed)} / {len(sp['pool'])} applicants unchanged", changed or "")

    rows = []
    for qid in sp["dev"]:
        pid, lang = q[qid]["profile_id"], q[qid]["cv_lang"]
        src = json.loads((DATA / "data" / "profiles" / f"{pid}.json").read_text(encoding="utf-8"))
        doc = extract(DATA / man[pid][f"{lang}_path"])
        student = q[qid]["filters"]["contracts"] == ["STAGE"]
        out = {}
        for v in ["G1", "G2", "G3"]:
            p = prof.profile_document(add_gap(doc, src, lang, v)[0], ref)
            feats = [{**skill_features(skills, p, offers[o]), **level_features(p, offers[o], student)} for o in oids]
            feats = [{k: None if isinstance(x, float) and math.isnan(x) else x for k, x in f.items()} for f in feats]
            out[v] = (profile_query(p), p.mois_experience_total, feats,  # NaN != NaN: compared as None
                      [x.intitule_normalise for x in p.experiences])
        old = {v: CandidateProfile.model_validate_json(
            (OUT / "profiles" / "plain" / f"{qid}__{v}.json").read_text(encoding="utf-8")) for v in ["G2", "G3"]}
        rows.append({"qid": qid,
                     "G2_same_as_G1": out["G2"] == out["G1"], "G3_same_as_G1": out["G3"] == out["G1"],
                     "months_G1": out["G1"][1], "months_G2_before": old["G2"].mois_experience_total,
                     "months_G2_after": out["G2"][1],
                     "jobs_G2_before": [x.intitule_normalise for x in old["G2"].experiences],
                     "jobs_G2_after": out["G2"][3]})
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    n2, n3 = sum(r["G2_same_as_G1"] for r in rows), sum(r["G3_same_as_G1"] for r in rows)
    print(f"G2 identical to G1: {n2} / {len(rows)}; G3 identical to G1: {n3} / {len(rows)}")
    (OUT / "leave_fix_dev.json").write_text(json.dumps({"changed_applicants": changed, "dev": rows},
                                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
