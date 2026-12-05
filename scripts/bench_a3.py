"""Benchmark of A3 learners (dev only): the same 5-fold grouped cross-validation on the 30 A3 training
candidates as scripts/a3_eval.py, with every learner given the same 14 features.

The A3 test candidates are not read (they are spent). The method chosen here is scored once on the
fresh sealed test (data/fresh), not on the old test.

  python scripts/bench_a3.py
"""
import json
import random
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from a3_eval import A3, PARAMS, ROUNDS, SEEDS, by_qid, evaluate  # noqa: E402
from autolabel import ROOT  # noqa: E402
from offres.features import FEATURES  # noqa: E402

OUT = ROOT / "reports" / "bench_a3.md"


def mat(rows):
    return np.array([[r[f] for f in FEATURES] for r in rows], dtype=float), np.array([r["grade"] for r in rows])


def lgb_rank(params, rounds):
    def fit(rows, seed):
        import lightgbm as lgb
        rows = sorted(rows, key=lambda r: r["qid"])
        X, y = mat(rows)
        sizes = [sum(1 for r in rows if r["qid"] == q) for q in sorted({r["qid"] for r in rows})]
        m = lgb.train({**params, "seed": seed}, lgb.Dataset(X, y, group=sizes), num_boost_round=rounds)
        return lambda R: m.predict(mat(R)[0])
    return fit


def lgb_point(rounds=150):
    def fit(rows, seed):
        import lightgbm as lgb
        X, y = mat(rows)
        p = {k: v for k, v in PARAMS.items() if not k.startswith("lambdarank")}
        m = lgb.train({**p, "objective": "regression", "seed": seed}, lgb.Dataset(X, y), num_boost_round=rounds)
        return lambda R: m.predict(mat(R)[0])
    return fit


def sk(make, classify=False, standardise=True):
    def fit(rows, seed):
        from sklearn.pipeline import make_pipeline
        from sklearn.impute import SimpleImputer
        from sklearn.preprocessing import StandardScaler
        X, y = mat(rows)
        if classify:
            y = (y >= 2).astype(int)
        steps = ([SimpleImputer(strategy="median", add_indicator=True), StandardScaler()] if standardise else []) + [make(seed)]
        m = make_pipeline(*steps).fit(X, y)
        if classify:
            return lambda R: m.predict_proba(mat(R)[0])[:, 1]
        return lambda R: m.predict(mat(R)[0])
    return fit


def pairwise_logreg(C=1.0):
    """RankNet-style linear model: logistic regression on feature differences of pairs of the same candidate."""
    def fit(rows, seed):
        from sklearn.linear_model import LogisticRegression
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        X, y = mat(rows)
        sc = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler()).fit(X)
        Xs = sc.transform(X)
        idx = {}
        for i, r in enumerate(rows):
            idx.setdefault(r["qid"], []).append(i)
        D, L = [], []
        for ii in idx.values():
            for a in ii:
                for b in ii:
                    if y[a] > y[b]:
                        D += [Xs[a] - Xs[b], Xs[b] - Xs[a]]
                        L += [1, 0]
        m = LogisticRegression(C=C, max_iter=2000, random_state=seed).fit(np.array(D), np.array(L))
        return lambda R: sc.transform(mat(R)[0]) @ m.coef_[0]
    return fit


def learners():
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import LogisticRegression, Ridge
    L = {"LightGBM lambdarank (current, 7 leaves, 150 rounds)": lgb_rank(PARAMS, ROUNDS)}
    for leaves, rounds in [(3, 150), (15, 150), (7, 75), (7, 300)]:
        L[f"LightGBM lambdarank ({leaves} leaves, {rounds} rounds)"] = lgb_rank({**PARAMS, "num_leaves": leaves}, rounds)
    L["LightGBM regression (pointwise)"] = lgb_point()
    L["HistGradientBoosting regression"] = sk(lambda s: HistGradientBoostingRegressor(max_leaf_nodes=7, learning_rate=0.05, max_iter=150, random_state=s), standardise=False)
    L["Random forest regression"] = sk(lambda s: RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=s), standardise=False)
    L["Ridge regression"] = sk(lambda s: Ridge(alpha=1.0))
    L["Logistic regression (grade >= 2)"] = sk(lambda s: LogisticRegression(C=1.0, max_iter=2000, random_state=s), classify=True)
    L["Pairwise logistic (linear RankNet)"] = pairwise_logreg()
    return L


def cv_scores(train, fit):
    qids = sorted({r["qid"] for r in train})
    folds = [qids[i::5] for i in range(5)]
    per_seed, per_q = [], []
    for seed in SEEDS:
        scores = {}
        for fold in folds:
            f = fit([r for r in train if r["qid"] not in fold], seed)
            held = [r for r in train if r["qid"] in fold]
            for r, s in zip(held, f(held)):
                scores[(r["qid"], r["offer_id"])] = float(s)
        per_seed.append(evaluate(by_qid(train), lambda r: scores[(r["qid"], r["offer_id"])]))
        per_q.append(scores)
    return per_seed, per_q


def per_candidate_ndcg(train, scores):
    from a3_eval import ndcg
    out = {}
    for q, rows in by_qid(train).items():
        if not any(r["grade"] for r in rows):
            continue
        ranked = sorted(rows, key=lambda r: -scores[(r["qid"], r["offer_id"])])
        out[q] = ndcg([r["grade"] for r in ranked], 10)
    return out


def main():
    rows = json.loads((A3 / "features.json").read_text(encoding="utf-8"))["rows"]
    train = [r for r in rows if r["split"] == "train"]
    base = evaluate(by_qid(train), lambda r: r["cos_dense"])
    res, nd = {}, {}
    for name, fit in learners().items():
        per_seed, per_q = cv_scores(train, fit)
        res[name] = per_seed
        # per-candidate NDCG@10, averaged over seeds, for the paired bootstrap
        pcs = [per_candidate_ndcg(train, s) for s in per_q]
        nd[name] = {q: statistics.mean(p[q] for p in pcs) for q in pcs[0]}
        print(name, round(statistics.mean(p["ndcg@10"] for p in per_seed), 4), flush=True)
    cur = "LightGBM lambdarank (current, 7 leaves, 150 rounds)"
    rng = random.Random(2026)
    qs = sorted(nd[cur])
    lines = ["# A3 learner benchmark (dev only: cross-validation on the 30 A3 training candidates)", "",
             "Same protocol as A3 (5 folds by candidate, seeds 42-44, 14 features). The spent A3 test is not read.",
             "Gain vs current: paired bootstrap over candidates (2,000 resamples) of the NDCG@10 difference.", "",
             "| Learner | NDCG@10 | NDCG@5 | MRR | MAP | vs cosine | Δ vs current (95 % CI) |",
             "|---|---|---|---|---|---|---|",
             f"| cosine (baseline) | {base['ndcg@10']:.3f} | {base['ndcg@5']:.3f} | {base['mrr']:.3f} | {base['map']:.3f} | — | — |"]
    for name, per_seed in res.items():
        m = {k: statistics.mean(p[k] for p in per_seed) for k in ("ndcg@10", "ndcg@5", "mrr", "map")}
        diffs = [nd[name][q] - nd[cur][q] for q in qs]
        boots = sorted(statistics.mean(rng.choice(diffs) for _ in qs) for _ in range(2000))
        ci = "—" if name == cur else f"{statistics.mean(diffs):+.3f} ({boots[50]:+.3f} to {boots[1949]:+.3f})"
        lines.append(f"| {name} | {m['ndcg@10']:.3f} | {m['ndcg@5']:.3f} | {m['mrr']:.3f} | {m['map']:.3f} | "
                     f"{m['ndcg@10'] / base['ndcg@10'] - 1:+.1%} | {ci} |")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
