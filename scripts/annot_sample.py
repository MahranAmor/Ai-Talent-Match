"""Human check of Claude's gold labels: draw the blind samples shown by the Annotation page.

Writes data/annotation/items.json (what the annotator sees, without any label) and
data/annotation/claude.json (Claude's labels, never sent to the page before a task is finished).
All items come from synthetic CVs (invented people) and public offers; no real CV is used.

  python scripts/annot_sample.py            # refuses to overwrite an existing sample
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a3_pairs import offer_sheet  # noqa: E402
from autolabel import DATA  # noqa: E402
from offres.importer import load_corpus  # noqa: E402

OUT = DATA / "annotation"
SEED = 2026
N_A3, N_A7, N_A2, N_A6 = 32, 28, 50, 40
STRATA_A4 = [("S", 65), ("UC", 33), ("F", 2)]  # full system: 507 S, 47 U/C, 2 F


def a4(rng):
    labels = json.loads((DATA / "a4" / "labels_test.json").read_text(encoding="utf-8"))
    jobs = {j["app_id"]: j for j in json.loads((DATA / "a4" / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    run = DATA / "a4" / "runs" / "test" / "rag_schema+nli_s42"
    pool = []
    for key, lab in labels.items():
        cond, app_id = key.split("/")
        if cond != "rag_schema+nli_s42":
            continue
        units = json.loads((run / f"{app_id}.json").read_text(encoding="utf-8"))["units"]
        pool += [(app_id, i, units[i]["texte"], c) for i, c in enumerate(lab) if c != "-"]
    # stratified: unsupported and no-fact sentences are rare in the full system, and an agreement measure
    # needs enough of each; the report reweights by the true shares (STRATA_A4)
    picked = []
    for labs, n in STRATA_A4:
        picked += rng.sample([x for x in pool if x[3] in labs], n)
    picked.sort(key=lambda x: (x[0], x[1]))
    items, gold = [], {}
    for app_id, i, text, c in picked:
        j = jobs[app_id]
        iid = f"{app_id}#{i}"
        items.append({"id": iid, "group": app_id, "text": text,
                      "cv": [p["text"] for p in j["cv_passages"]], "offer": [p["text"] for p in j["offer_passages"]]})
        gold[iid] = c
    return items, gold


def fit(rng, offers):
    """A3 and A7 pairs (grades 0-3), grouped by candidate so a CV is read once."""
    profiles = DATA / "offers" / "eval" / "profiles"
    a3 = [p for p in json.loads((DATA / "offers" / "a3" / "pairs.json").read_text(encoding="utf-8"))["pairs"]
          if p["split"] == "test"]
    a7 = json.loads((DATA / "a7" / "grades_test.json").read_text(encoding="utf-8"))["grades"]
    items, gold = [], {}
    for src, pairs, n in (("a3", a3, N_A3), ("a7", a7, N_A7)):
        by_q = defaultdict(list)
        for p in pairs:
            by_q[p["qid"]].append(p)
        qids = sorted(by_q)
        rng.shuffle(qids)
        chosen = []
        for q in qids:
            if len(chosen) >= n:
                break
            take = by_q[q][: n - len(chosen)]
            rng.shuffle(take)
            chosen += take
        for p in chosen:
            iid = f"{src}:{p['qid']}|{p['offer_id']}"
            cv = json.loads((profiles / f"{p['qid']}.json").read_text(encoding="utf-8"))["texte_normalise"]
            items.append({"id": iid, "group": f"{src}:{p['qid']}", "cv_text": cv, "offer_text": offer_sheet(offers[p["offer_id"]])})
            gold[iid] = int(p["grade"])
    return items, gold


def a2(rng, offers):
    labels = json.loads((DATA / "offers" / "eval" / "offer_labels.json").read_text(encoding="utf-8"))["offers"]
    ids = sorted(labels)
    picked = rng.sample(ids, N_A2)
    items = [{"id": oid, "group": oid, "offer_text": offer_sheet(offers[oid], max_chars=2400)} for oid in picked]
    return items, {oid: labels[oid] for oid in picked}


def a6(rng):
    g = json.loads((DATA / "a6" / "grades_test.json").read_text(encoding="utf-8"))
    g["units"] = json.loads((DATA / "a6" / "grading_units.json").read_text(encoding="utf-8"))
    briefs = {}
    for f in (DATA / "a6" / "runs" / "test" / "draft").glob("*.json"):
        b = json.loads(f.read_text(encoding="utf-8"))["brief"]
        briefs[b["offer_id"]] = {k: b.get(k) for k in ("title", "language", "contract", "city", "remote", "seniority")} | \
                                {"skills": [s["text"] for s in b.get("skills", [])]}
    keys = sorted(k for k, u in g["units"].items() if u["offer_id"] in briefs)
    flagged = [k for k in keys if k in g["flagged"]]
    rest = [k for k in keys if k not in g["flagged"]]
    # flagged lines are rare: take up to a quarter of the sample from them so both answers occur
    nf = min(len(flagged), N_A6 // 4)
    picked = rng.sample(flagged, nf) + rng.sample(rest, N_A6 - nf)
    rng.shuffle(picked)
    picked.sort(key=lambda k: g["units"][k]["offer_id"])
    items = [{"id": k, "group": g["units"][k]["offer_id"], "text": g["units"][k]["line"], "brief": briefs[g["units"][k]["offer_id"]]}
             for k in picked]
    return items, {k: ("U" if k in g["flagged"] else "S") for k in picked}


def main():
    if (OUT / "items.json").exists():
        sys.exit("data/annotation/items.json exists: the sample is drawn once.")
    rng = random.Random(SEED)
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    tasks, gold = {}, {}
    for name, fn in (("a4", lambda: a4(rng)), ("fit", lambda: fit(rng, offers)), ("a2", lambda: a2(rng, offers)), ("a6", lambda: a6(rng))):
        tasks[name], gold[name] = fn()
        print(name, len(tasks[name]), "items")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "items.json").write_text(json.dumps({"seed": SEED, "tasks": tasks}, ensure_ascii=False), encoding="utf-8")
    (OUT / "claude.json").write_text(json.dumps(gold, ensure_ascii=False, indent=0), encoding="utf-8")


if __name__ == "__main__":
    main()
