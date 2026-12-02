"""Split the synthetic profiles into train, dev and test, by profile ID and never by PDF.

The French and English CVs of one profile share every fact, so they must land in the same set.

1. Test (20): profiles are ordered by domain and seniority, shuffled inside each group (seed 42),
   and every fifth one goes to test. This choice is frozen: the test set must never change.
2. Train (60) and dev (20): the remaining profiles are ordered by seniority first, then domain,
   and dealt train, train, train, dev, so every seniority level appears in dev.
"""
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "output" / "manifest.csv"
OUT = ROOT / "splits" / "synthetic.json"
SENIORITY = ["student", "junior", "mid", "senior"]


def shuffled_groups(rows: list[dict], key, rng: random.Random) -> list[dict]:
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    ordered = []
    for k in sorted(groups):
        group = sorted(groups[k], key=lambda r: r["id"])
        rng.shuffle(group)
        ordered += group
    return ordered


def main() -> None:
    rows = list(csv.DictReader(MANIFEST.open(encoding="utf-8")))
    rng = random.Random(42)

    ordered = shuffled_groups(rows, lambda r: (r["domain"], r["seniority"]), rng)
    test = [r for i, r in enumerate(ordered) if i % 5 == 4]
    rest = [r for i, r in enumerate(ordered) if i % 5 != 4]
    rest = shuffled_groups(rest, lambda r: (SENIORITY.index(r["seniority"]), r["domain"]), rng)

    split = {"train": [], "dev": [], "test": [r["id"] for r in test]}
    for i, r in enumerate(rest):
        split["dev" if i % 4 == 3 else "train"].append(r["id"])
    by_id = {r["id"]: r["seniority"] for r in rows}
    seniority = {name: Counter(by_id[i] for i in ids) for name, ids in split.items()}

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({
        "description": "Synthetic CV profiles split by profile ID; each profile has a French and an English PDF.",
        "seed": 42,
        **{name: sorted(ids) for name, ids in split.items()},
    }, indent=1), encoding="utf-8")
    for name, ids in split.items():
        print(f"{name:<5} {len(ids):>3} profiles ({2 * len(ids)} PDFs)  {dict(seniority[name])}")
    print("written to", OUT.relative_to(ROOT))
    split_varied()


# Varied set (P101-P130): one template per profile, so splitting by template is splitting by
# profile. The test templates are never seen during development: they measure unseen styles.
VARIED_MANIFEST = ROOT / "data" / "varied" / "output_varied" / "manifest.csv"
VARIED_OUT = ROOT / "splits" / "varied.json"
VARIED_TEMPLATES = {
    "train": ["T01", "T02", "T03", "T04"],
    "dev": ["T05", "T06"],
    "test": ["T07", "T08"],
    "out_of_scope": ["T09", "T10"],  # two-column layouts: stage 1 must reject them
}


def split_varied() -> None:
    rows = list(csv.DictReader(VARIED_MANIFEST.open(encoding="utf-8")))
    split = {name: sorted(r["id"] for r in rows if r["template"] in tpls) for name, tpls in VARIED_TEMPLATES.items()}
    assert sum(map(len, split.values())) == len(rows), "a template is missing from VARIED_TEMPLATES"
    VARIED_OUT.write_text(json.dumps({
        "description": "Varied CV profiles (10 templates) split by template; test templates are unseen styles.",
        "templates": VARIED_TEMPLATES, **split,
    }, indent=1), encoding="utf-8")
    for name, ids in split.items():
        print(f"varied {name:<12} {len(ids):>2} profiles  templates {VARIED_TEMPLATES[name]}")
    print("written to", VARIED_OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
