"""A7 offers and applicant pools (docs/annotation-a7.md) -> splits/a7.json + grading sheets.

Sheets are grouped by applicant (data/a7/sheets/QPxxx.txt: CV text, then the 2-4 offers the person
applied to, shuffled). Nothing here reads an A3 or A7 score.
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a3_pairs import offer_sheet  # noqa: E402
from autolabel import DATA, ROOT  # noqa: E402
from offres.importer import load_corpus  # noqa: E402

EVAL = DATA / "offers" / "eval"
OUT = DATA / "a7"
SEED, POOL, N_DEV = 2026, 12, 4


def main():
    rng = random.Random(SEED)
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    labels = json.loads((EVAL / "offer_labels.json").read_text(encoding="utf-8"))["offers"]
    queries = json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"]
    a3 = json.loads((DATA / "offers" / "a3" / "pairs.json").read_text(encoding="utf-8"))["pairs"]
    used_q, used_o = {p["qid"] for p in a3}, {p["offer_id"] for p in a3}
    free = sorted((q for q in queries if q["qid"] not in used_q), key=lambda q: q["qid"])
    domains = sorted({q["domain"] for q in free})

    def candidates(d):
        return sorted(oid for oid, l in labels.items() if l["domains"].get(d) == 2 and oid not in used_o
                      and oid in offers and offers[oid].language in ("fr", "en"))

    test = {d: rng.choice(candidates(d)) for d in domains}
    dev_domains = rng.sample(domains, N_DEV)
    dev = {d: rng.choice([o for o in candidates(d) if o != test[d]]) for d in dev_domains}

    def pool(oid):
        doms = labels[oid]["domains"]
        primary = [q["qid"] for q in free if doms.get(q["domain"]) == 2]
        second = [q["qid"] for q in free if doms.get(q["domain"]) == 1]
        other = [q["qid"] for q in free if q["domain"] not in doms]
        rng.shuffle(second)
        rng.shuffle(other)
        out = primary[:POOL]
        out += second[:max(0, min(len(second), POOL - len(out) - 3))]
        out += other[:POOL - len(out)]
        return sorted(out)

    split = {"description": "A7 offers and applicant pools (docs/annotation-a7.md). Applicants are the 60 synthetic "
                            "profiles not used in A3. Test is scored once, after the user's go.",
             "seed": SEED, "dev": {}, "test": {}}
    for name, chosen in (("dev", dev), ("test", test)):
        for d, oid in sorted(chosen.items()):
            split[name][oid] = {"domain": d, "applicants": pool(oid)}
    (ROOT / "splits" / "a7.json").write_text(json.dumps(split, indent=1), encoding="utf-8")

    # grading sheets, by applicant; dev and test sheets apart so the test can stay unread
    for name in ("dev", "test"):
        by_q = {}
        for oid, v in split[name].items():
            for qid in v["applicants"]:
                by_q.setdefault(qid, []).append(oid)
        d = OUT / "sheets" / name
        d.mkdir(parents=True, exist_ok=True)
        for qid, oids in sorted(by_q.items()):
            rng.shuffle(oids)
            cv = json.loads((EVAL / "profiles" / f"{qid}.json").read_text(encoding="utf-8"))["texte_normalise"]
            sheet = [f"##### {qid}", cv, ""]
            for oid in oids:
                sheet += [f"===== {oid}", offer_sheet(offers[oid]), ""]
            (d / f"{qid}.txt").write_text("\n".join(sheet), encoding="utf-8")
        n = sum(len(v["applicants"]) for v in split[name].values())
        print(name, len(split[name]), "offers,", n, "pairs,", len(by_q), "applicants")
    for name in ("dev", "test"):
        for oid, v in split[name].items():
            print(name, oid, v["domain"], offers[oid].language, offers[oid].title[:50], len(v["applicants"]))


if __name__ == "__main__":
    main()
