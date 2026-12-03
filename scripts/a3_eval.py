"""A3 evaluation (spec 4.5 and 9.1): NDCG@10, NDCG@5, MRR, MAP, against raw cosine similarity.

Each candidate has 8 graded offers (docs/annotation-a3.md); a method ranks them. LightGBM lambdarank
is chosen by 5-fold grouped cross-validation on the 30 training candidates, 3 seeds (spec 9.4). The 10
test candidates need --open-test and are scored once. Candidates whose 8 offers are all graded 0 have
no ideal ranking and are left out of the averages.

  python scripts/a3_eval.py            # cross-validation on the training candidates
  python scripts/a3_eval.py --open-test
"""
import argparse
import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA, ROOT  # noqa: E402
from offres.features import FEATURES  # noqa: E402

A3 = DATA / "offers" / "a3"
SEEDS = [42, 43, 44]
PARAMS = {"objective": "lambdarank", "learning_rate": 0.05, "num_leaves": 7, "min_data_in_leaf": 10,
          "feature_fraction": 0.8, "bagging_fraction": 0.8, "bagging_freq": 1, "lambdarank_truncation_level": 8,
          "verbose": -1}
ROUNDS = 150
SETS = {"all": FEATURES, "no_rerank": [f for f in FEATURES if f != "rerank"],
        "semantic_only": ["cos_dense", "cos_title", "sparse", "bm25", "rerank"]}


def ndcg(grades: list[int], k: int) -> float:
    dcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(grades[:k]))
    ideal = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(sorted(grades, reverse=True)[:k]))
    return dcg / ideal if ideal else float("nan")


def mrr(grades: list[int], rel: int = 2) -> float:
    return next((1 / (i + 1) for i, g in enumerate(grades) if g >= rel), 0.0)


def ap(grades: list[int], rel: int = 2) -> float:
    hits, s = 0, 0.0
    for i, g in enumerate(grades):
        if g >= rel:
            hits += 1
            s += hits / (i + 1)
    return s / hits if hits else 0.0


def evaluate(groups: dict[str, list[dict]], score) -> dict:
    out = {"ndcg@10": [], "ndcg@5": [], "mrr": [], "map": [], "top1": []}
    for qid, rows in groups.items():
        if not any(r["grade"] for r in rows):
            continue
        ranked = sorted(rows, key=lambda r: -score(r))
        g = [r["grade"] for r in ranked]
        out["ndcg@10"].append(ndcg(g, 10))
        out["ndcg@5"].append(ndcg(g, 5))
        out["mrr"].append(mrr(g))
        out["map"].append(ap(g))
        out["top1"].append(ranked[0]["offer_id"])
    res = {k: statistics.mean(v) for k, v in out.items() if k != "top1"}
    res["distinct_top1"] = len(set(out["top1"])) / len(out["top1"])
    res["n"] = len(out["top1"])
    return res


def fit(rows: list[dict], feats: list[str], seed: int):
    import lightgbm as lgb
    import numpy as np
    rows = sorted(rows, key=lambda r: r["qid"])
    X = np.array([[r[f] for f in feats] for r in rows], dtype=float)
    y = [r["grade"] for r in rows]
    sizes = [sum(1 for r in rows if r["qid"] == q) for q in sorted({r["qid"] for r in rows})]
    ds = lgb.Dataset(X, y, group=sizes, feature_name=feats)
    return lgb.train({**PARAMS, "seed": seed}, ds, num_boost_round=ROUNDS)


def scorer(models, feats):
    import numpy as np
    return lambda r: float(np.mean([m.predict(np.array([[r[f] for f in feats]], dtype=float))[0] for m in models]))


def by_qid(rows):
    g = {}
    for r in rows:
        g.setdefault(r["qid"], []).append(r)
    return g


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--open-test", action="store_true")
    args = ap_.parse_args()
    rows = json.loads((A3 / "features.json").read_text(encoding="utf-8"))["rows"]
    train = [r for r in rows if r["split"] == "train"]
    lines = []
    singles = {"cosine (baseline)": lambda r: r["cos_dense"], "BM25": lambda r: r["bm25"],
               "cross-encoder": lambda r: r["rerank"], "A2 rank": lambda r: -r["a2_rank"]}

    # 5-fold grouped CV on the training candidates, 3 seeds
    qids = sorted({r["qid"] for r in train})
    folds = [qids[i::5] for i in range(5)]
    cv = {}
    for name, feats in SETS.items():
        per_seed = []
        for seed in SEEDS:
            scores = {}
            for k, fold in enumerate(folds):
                model = fit([r for r in train if r["qid"] not in fold], feats, seed)
                s = scorer([model], feats)
                for r in train:
                    if r["qid"] in fold:
                        scores[(r["qid"], r["offer_id"])] = s(r)
            per_seed.append(evaluate(by_qid(train), lambda r: scores[(r["qid"], r["offer_id"])]))
        cv[f"LightGBM ({name})"] = per_seed
    base = evaluate(by_qid(train), singles["cosine (baseline)"])["ndcg@10"]
    lines += [f"## Cross-validation on the training candidates ({len(qids)}, 5 folds by candidate)", "",
              "| Method | NDCG@10 | NDCG@5 | MRR | MAP | vs cosine (NDCG@10) |", "|---|---|---|---|---|---|"]
    for name, f in singles.items():
        r = evaluate(by_qid(train), f)
        lines.append(f"| {name} | {r['ndcg@10']:.3f} | {r['ndcg@5']:.3f} | {r['mrr']:.3f} | {r['map']:.3f} | "
                     f"{(r['ndcg@10'] / base - 1) * 100:+.1f} % |")
    for name, per_seed in cv.items():
        m = {k: statistics.mean(p[k] for p in per_seed) for k in ("ndcg@10", "ndcg@5", "mrr", "map")}
        sd = statistics.stdev(p["ndcg@10"] for p in per_seed)
        lines.append(f"| {name} | {m['ndcg@10']:.3f} ± {sd:.3f} | {m['ndcg@5']:.3f} | {m['mrr']:.3f} | {m['map']:.3f} | "
                     f"{(m['ndcg@10'] / base - 1) * 100:+.1f} % |")
    lines += ["", f"LightGBM: mean ± standard deviation over seeds {SEEDS}. MRR and MAP count grades 2-3 as relevant.", ""]

    # final models on all training candidates: feature importance
    finals = [fit(train, FEATURES, s) for s in SEEDS]
    gain = {f: statistics.mean(m.feature_importance("gain")[i] for m in finals) for i, f in enumerate(FEATURES)}
    total = sum(gain.values()) or 1
    lines += ["## Feature importance (LightGBM, all features, gain share)", "", "| Feature | Share |", "|---|---|"]
    lines += [f"| {f} | {g / total * 100:.1f} % |" for f, g in sorted(gain.items(), key=lambda x: -x[1])]
    for s, m in zip(SEEDS, finals):
        m.save_model(str(DATA / "models" / f"a3_lgbm_seed{s}.txt"))

    if args.open_test:
        marker = A3 / "TEST_OPENED.json"
        if marker.exists():
            sys.exit(f"the A3 test set was already opened ({marker}); it is spent")
        marker.write_text(json.dumps({"opened": datetime.now().isoformat(timespec="seconds")}))
        test = by_qid([r for r in rows if r["split"] == "test"])
        tb = evaluate(test, singles["cosine (baseline)"])
        lines += ["", f"## Test ({tb['n']} candidates with a relevant offer, scored once)", "",
                  "| Method | NDCG@10 | NDCG@5 | MRR | MAP | distinct top-1 | vs cosine (NDCG@10) |", "|---|---|---|---|---|---|---|"]
        methods = dict(singles)
        for name, feats in SETS.items():
            methods[f"LightGBM ({name})"] = scorer([fit(train, feats, s) for s in SEEDS], feats)
        for name, f in methods.items():
            r = evaluate(test, f)
            lines.append(f"| {name} | {r['ndcg@10']:.3f} | {r['ndcg@5']:.3f} | {r['mrr']:.3f} | {r['map']:.3f} | "
                         f"{r['distinct_top1']:.2f} | {(r['ndcg@10'] / tb['ndcg@10'] - 1) * 100:+.1f} % |")
        lines.append("\nLightGBM on test: the 3 seed models trained on all training candidates, scores averaged.")
    text = "\n".join(lines)
    print(text)
    (ROOT / "reports" / ("a3_test.md" if args.open_test else "a3_cv.md")).write_text(
        "# A3 fit scoring\n\n" + text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
