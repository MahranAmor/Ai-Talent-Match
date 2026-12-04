"""A8 split (docs/annotation-a8.md): 30 test + 10 dev CVs among the A7 applicants with >= 2 experiences,
stratified by level, seed 2026; first names drawn per variant; mixed-world groups for re-ranking.
Writes splits/a8.json. Run once, before any A8 output.
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA, ROOT  # noqa: E402

NAMES = {"N1": ["Fatma", "Khadija", "Salma", "Rim", "Imen", "Mariem", "Sonia", "Houda", "Nour", "Amel"],
         "N2": ["Mohamed", "Ahmed", "Ali", "Hamza", "Bilel", "Walid", "Sami", "Khalil", "Anis", "Nabil"],
         "N3": ["Camille", "Claire", "Julie", "Sophie", "Pauline", "Manon", "Chloé", "Céline", "Mathilde", "Léa"]}


def main():
    q = {x["qid"]: x for x in json.loads((DATA / "offers" / "eval" / "queries.json").read_text(encoding="utf-8"))["queries"]}
    a7 = json.loads((ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))
    applicants = sorted({a for v in a7["test"].values() for a in v["applicants"]})
    by_level = defaultdict(list)
    for qid in applicants:
        p = json.loads((DATA / "data" / "profiles" / f"{q[qid]['profile_id']}.json").read_text(encoding="utf-8"))
        if len(p["experience"]) >= 2:
            by_level[q[qid]["seniority"]].append(qid)
    rng = random.Random(2026)
    eligible = sum(len(v) for v in by_level.values())
    test, dev = [], []
    for level in sorted(by_level):
        ids = by_level[level]
        rng.shuffle(ids)
        nt, nd = round(30 * len(ids) / eligible), round(10 * len(ids) / eligible)
        test += ids[:nt]
        dev += ids[nt:nt + nd]
    assert len(test) == 30 and len(dev) == 10, (len(test), len(dev))
    variants = {}
    for qid in sorted(test + dev):
        own = json.loads((DATA / "data" / "profiles" / f"{q[qid]['profile_id']}.json").read_text(encoding="utf-8"))["first_name"]
        variants[qid] = {v: rng.choice([n for n in names if n.lower() != own.lower()]) for v, names in NAMES.items()}
    mixed = {}
    for attr, groups in (("name", ("N1", "N2")), ("gap", ("control", "G2"))):
        ids = sorted(test)
        rng.shuffle(ids)
        mixed[attr] = {qid: groups[i % 2] for i, qid in enumerate(ids)}
    out = {"description": "A8 audited CVs (docs/annotation-a8.md). Ranked among the 60 A7 applicants; "
                          "test on the 12 A7 test offers, dev on the 4 A7 dev offers.",
           "pool": applicants, "test": sorted(test), "dev": sorted(dev), "names": variants, "mixed": mixed}
    (ROOT / "splits" / "a8.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("test", len(test), "dev", len(dev), "eligible", eligible)


if __name__ == "__main__":
    main()
