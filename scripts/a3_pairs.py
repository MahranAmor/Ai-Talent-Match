"""A3 pairs (docs/annotation-a3.md): 40 synthetic profiles x 8 offers from A2's default pre-selection.

Writes data/offers/a3/pairs.json (no grades) and one grading sheet per profile in
data/offers/a3/sheets/ (CV text + 8 offers, shuffled, without rank).
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.preselect import Preselector  # noqa: E402
from offres.schema import SearchFilters  # noqa: E402
from offres.sections import split_sections  # noqa: E402

EVAL = DATA / "offers" / "eval"
OUT = DATA / "offers" / "a3"
N_PROFILES, SEED = 40, 2026


def offer_sheet(o, max_chars: int = 1600) -> str:
    secs = dict(split_sections(o.description))
    body = "\n".join(f"[{s}] {secs[s]}" for s in ("missions", "profil") if secs.get(s))
    if not body:
        body = o.description
    return f"{o.title} — {o.company}\n{body[:max_chars]}"


def main():
    offers = load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")
    by_id = {o.offer_id: o for o in offers}
    pre = Preselector(offers)
    queries = json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"]
    rng = random.Random(SEED)

    pools = {}
    for q in queries:
        f = SearchFilters(**q["filters"])
        pools[q["qid"]] = [o for o, _ in pre(q["query"], f, q["experience_months"], f.contracts == ["STAGE"])]
    by_domain = defaultdict(list)
    for q in queries:
        if len(pools[q["qid"]]) >= 30:  # enough offers to sample ranks 21-50
            by_domain[q["domain"]].append(q)
    chosen = []
    for d in sorted(by_domain):
        rng.shuffle(by_domain[d])
        chosen += by_domain[d][:3]
    rest = [q for d in sorted(by_domain) for q in by_domain[d][3:]]
    rng.shuffle(rest)
    chosen += rest[:N_PROFILES - len(chosen)]

    domains = sorted({q["domain"] for q in chosen})
    rng.shuffle(domains)
    test = set()
    for d in domains[:10]:  # one held-out profile in each of 10 domains
        test.add(rng.choice([q["qid"] for q in chosen if q["domain"] == d]))

    (OUT / "sheets").mkdir(parents=True, exist_ok=True)
    pairs = []
    for q in chosen:
        pool = pools[q["qid"]]
        picked = pool[:3] + rng.sample(pool[3:20], 3) + rng.sample(pool[20:50], 2)
        ranks = {o: pool.index(o) + 1 for o in picked}
        rng.shuffle(picked)
        cv = json.loads((EVAL / "profiles" / f"{q['qid']}.json").read_text(encoding="utf-8"))["texte_normalise"]
        sheet = [f"##### {q['qid']}", cv, ""]
        for o in picked:
            pairs.append({"pair_id": f"{q['qid']}|{o}", "qid": q["qid"], "offer_id": o, "a2_rank": ranks[o],
                          "split": "test" if q["qid"] in test else "train", "domain": q["domain"]})
            sheet += [f"===== {o}", offer_sheet(by_id[o]), ""]
        (OUT / "sheets" / f"{q['qid']}.txt").write_text("\n".join(sheet), encoding="utf-8")
    (OUT / "pairs.json").write_text(json.dumps({"seed": SEED, "pairs": pairs}, indent=1), encoding="utf-8")
    print(len(chosen), "profiles,", len(pairs), "pairs,", sum(p["split"] == "test" for p in pairs), "test pairs")


if __name__ == "__main__":
    main()
