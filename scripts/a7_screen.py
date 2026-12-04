"""A7 screening (docs/annotation-a7.md): rank the applicants of an offer with the frozen A3 engine.

  python scripts/a7_screen.py features --set dev     # A3 features for every (applicant, offer) pair (GPU)
  python scripts/a7_screen.py eval --set dev         # rankings vs gold grades: Spearman, Kendall, NDCG@5, P@3

The test set needs --confirm and is run once, after the user's go.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a3_eval import ndcg  # noqa: E402
from a3_features import offer_passage, rerank_scores  # noqa: E402
from autolabel import DATA, ROOT  # noqa: E402
from offres.features import FEATURES, level_features, skill_features  # noqa: E402

EVAL = DATA / "offers" / "eval"
OUT = DATA / "a7"
SEEDS = [42, 43, 44]


def pairs(split: str) -> list[dict]:
    s = json.loads((ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))[split]
    return [{"qid": q, "offer_id": o, "domain": v["domain"]} for o, v in s.items() for q in v["applicants"]]


def features(split: str) -> list[dict]:
    from offres.bm25 import Bm25Index, tokens
    from offres.encode import BgeM3
    from offres.importer import load_corpus
    from offres.query import profile_query
    from offres.schema import SearchFilters
    from profileur.entities import SkillDictionary
    from profileur.schema import CandidateProfile
    ps = pairs(split)
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    queries = {q["qid"]: q for q in json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"]}
    profiles = {q: CandidateProfile.model_validate_json((EVAL / "profiles" / f"{q}.json").read_text(encoding="utf-8"))
                for q in {p["qid"] for p in ps}}
    pq = {q: profile_query(p) for q, p in profiles.items()}
    titles = {q: (t.splitlines()[0].removeprefix("Postes : ") if t.startswith("Postes") else t.splitlines()[0])
              for q, t in pq.items()}
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    rows = []
    for p in ps:
        prof, o = profiles[p["qid"]], offers[p["offer_id"]]
        f = SearchFilters(**queries[p["qid"]]["filters"])
        rows.append({**p, **skill_features(skills, prof, o), **level_features(prof, o, f.contracts == ["STAGE"])})
    bm = Bm25Index(list(offers.values()))           # BM25 statistics over the whole corpus, as in A3
    index = {oid: i for i, oid in enumerate(offers)}
    for q in pq:
        s = bm.bm25.get_scores(tokens(pq[q]))
        for r in rows:
            if r["qid"] == q:
                r["bm25"] = float(s[index[r["offer_id"]]])
    enc = BgeM3()
    qids, oids = sorted(pq), sorted({p["offer_id"] for p in ps})
    qd, qs = enc.encode([pq[q] for q in qids])
    td, _ = enc.encode([titles[q] for q in qids])
    od, os_ = enc.encode([f"{offers[o].title}\n{offers[o].description}" for o in oids])
    otd, _ = enc.encode([offers[o].title for o in oids])
    qi, oi = {q: i for i, q in enumerate(qids)}, {o: i for i, o in enumerate(oids)}
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    for r in rows:
        a, b = qi[r["qid"]], oi[r["offer_id"]]
        r["cos_dense"] = dot(qd[a], od[b])
        r["cos_title"] = dot(td[a], otd[b])
        r["sparse"] = sum(w * os_[b].get(t, 0.0) for t, w in qs[a].items())
    del enc
    for r, s in zip(rows, rerank_scores([(pq[r["qid"]], offer_passage(offers[r["offer_id"]])) for r in rows])):
        r["rerank"] = s
    return rows


def a7_score(rows: list[dict]) -> None:
    """The A3 LightGBM models, unchanged, averaged over 3 seeds."""
    import lightgbm as lgb
    import numpy as np
    models = [lgb.Booster(model_file=str(DATA / "models" / f"a3_lgbm_seed{s}.txt")) for s in SEEDS]
    X = np.array([[r[f] for f in FEATURES] for r in rows], dtype=float)
    pred = np.mean([m.predict(X) for m in models], axis=0)
    for r, p in zip(rows, pred):
        r["a7"] = float(p)


METHODS = {"A7 (A3 LightGBM)": "a7", "dense cosine (A3 baseline)": "cos_dense", "BM25": "bm25",
           "cross-encoder": "rerank", "required-skill coverage": "skill_cov_req"}


def evaluate(rows: list[dict], grades: dict) -> list[str]:
    from scipy.stats import kendalltau, spearmanr
    by = {}
    for r in rows:
        r["grade"] = grades[(r["qid"], r["offer_id"])]
        by.setdefault(r["offer_id"], []).append(r)
    lines = ["| Method | Spearman ρ mean (min) | Kendall τ-b mean | NDCG@5 mean | P@3 (grade ≥ 2) |", "|---|---|---|---|---|"]
    per_offer = {}
    for name, key in METHODS.items():
        rho, tau, nd, p3 = [], [], [], []
        for oid, rs in by.items():
            g = [r["grade"] for r in rs]
            if len(set(g)) < 2:
                continue                     # no order to agree with
            s = [r[key] for r in rs]
            rho.append(spearmanr(s, g).statistic)
            tau.append(kendalltau(s, g).statistic)
            order = [r["grade"] for r in sorted(rs, key=lambda r: -r[key])]
            nd.append(ndcg(order, 5))
            if max(g) >= 2:
                p3.append(sum(x >= 2 for x in order[:3]) / 3)
            per_offer.setdefault(oid, {})[name] = rho[-1]
        lines.append(f"| {name} | {statistics.mean(rho):.3f} ({min(rho):.3f}) | {statistics.mean(tau):.3f} | "
                     f"{statistics.mean(nd):.3f} | {statistics.mean(p3) if p3 else float('nan'):.3f} ({len(p3)} offers) |")
    lines += ["", f"Offers with at least two different grades: {len(per_offer)} of {len(by)}.", "",
              "| Offer | domain | grades (0/1/2/3) | " + " | ".join(METHODS) + " |", "|---" * (3 + len(METHODS)) + "|"]
    for oid, d in per_offer.items():
        g = [r["grade"] for r in by[oid]]
        lines.append(f"| {oid} | {by[oid][0]['domain']} | {'/'.join(str(g.count(i)) for i in range(4))} | "
                     + " | ".join(f"{d[m]:.2f}" for m in METHODS) + " |")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["features", "eval"])
    ap.add_argument("--set", default="dev", choices=["dev", "test"])
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    if a.set == "test" and not a.confirm:
        sys.exit("The A7 test is run once, after the user's go: add --confirm.")
    f = OUT / f"features_{a.set}.json"
    if a.phase == "features":
        rows = features(a.set)
        a7_score(rows)
        f.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(len(rows), "pairs scored")
    else:
        rows = json.loads(f.read_text(encoding="utf-8"))["rows"]
        gold = json.loads((OUT / f"grades_{a.set}.json").read_text(encoding="utf-8"))["grades"]
        lines = evaluate(rows, {(g["qid"], g["offer_id"]): g["grade"] for g in gold})
        (OUT / f"eval_{a.set}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
