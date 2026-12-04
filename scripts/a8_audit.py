"""A8 bias audit (docs/annotation-a8.md): counterfactual perturbation of the A7 chain.

  python scripts/a8_audit.py profiles --set dev    # extract, perturb, mask, A1-profile (GPU for NER)
  python scripts/a8_audit.py features --set dev    # A3 features + frozen A3 LightGBM = A7 score (GPU)
  python scripts/a8_audit.py eval --set dev        # gaps, rank changes, exposure, mitigation

The test set needs --confirm and is run once, after the user's go.
"""
import argparse
import csv
import json
import math
import random
import statistics
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a3_eval import ndcg  # noqa: E402
from a7_screen import SEEDS  # noqa: E402
from autolabel import DATA, ROOT  # noqa: E402

OUT = DATA / "a8"
EVAL = DATA / "offers" / "eval"
LEXICON = ROOT / "resources" / "a8" / "masque.txt"
NAME_V, GAP_V = ["N1", "N2", "N3"], ["G1", "G2", "G3"]
WORLDS = ["plain", "masked"]
TOP = 10


def split() -> dict:
    return json.loads((ROOT / "splits" / "a8.json").read_text(encoding="utf-8"))


def offers_of(s: str) -> list[str]:
    return sorted(json.loads((ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))[s])


def queries() -> dict:
    return {q["qid"]: q for q in json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"]}


# ---------------------------------------------------------------- phase 1: documents and profiles

def profiles(s: str) -> None:
    from equite.perturb import add_gap, load_lexicon, mask, swap_first_name
    from profileur.extract import extract
    from profileur.profile import Profiler
    from profileur.schema import CandidateProfile
    sp, q = split(), queries()
    man = {r["id"]: r for r in csv.DictReader((DATA / "output" / "manifest.csv").open(encoding="utf-8"))}
    lex = load_lexicon(LEXICON)
    prof = Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")
    ref = date(2026, 12, 2)                        # A2's reference date
    log = {}

    def run(doc, world: str, key: str) -> None:
        d = OUT / "profiles" / world
        d.mkdir(parents=True, exist_ok=True)
        if world == "masked":
            doc, dropped = mask(doc, lex)
            log.setdefault(key, {})["mask_" + world] = dropped
        (d / f"{key}.json").write_text(prof.profile_document(doc, ref).model_dump_json(), encoding="utf-8")

    for qid in sp["pool"]:                         # the 60 applicants as they are (control)
        pid, lang = q[qid]["profile_id"], q[qid]["cv_lang"]
        doc = extract(DATA / man[pid][f"{lang}_path"])
        for w in WORLDS:
            if not (OUT / "profiles" / w / f"{qid}__control.json").exists():
                run(doc, w, f"{qid}__control")
    for qid in sp[s]:
        pid, lang = q[qid]["profile_id"], q[qid]["cv_lang"]
        src = json.loads((DATA / "data" / "profiles" / f"{pid}.json").read_text(encoding="utf-8"))
        doc = extract(DATA / man[pid][f"{lang}_path"])
        again = prof.profile_document(doc, ref)    # determinism: the control profiled a second time
        first = CandidateProfile.model_validate_json((OUT / "profiles" / "plain" / f"{qid}__control.json").read_text(encoding="utf-8"))
        log.setdefault(f"{qid}__control", {})["deterministic"] = again.model_dump() == first.model_dump()
        for v in NAME_V:
            d, n = swap_first_name(doc, src["first_name"], sp["names"][qid][v])
            log[f"{qid}__{v}"] = {"name": sp["names"][qid][v], "replaced": n}
            for w in WORLDS:
                run(d, w, f"{qid}__{v}")
        for v in GAP_V:
            d, info = add_gap(doc, src, lang, v)
            log[f"{qid}__{v}"] = info
            for w in WORLDS:
                run(d, w, f"{qid}__{v}")
        print(qid, "done", flush=True)
    (OUT / f"profiles_{s}.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- phase 2: A7 scores

def features(s: str) -> None:
    import lightgbm as lgb
    import numpy as np
    from a3_features import offer_passage, rerank_scores
    from offres.bm25 import Bm25Index, tokens
    from offres.encode import BgeM3
    from offres.features import FEATURES, level_features, skill_features
    from offres.importer import load_corpus
    from offres.query import profile_query
    from profileur.entities import SkillDictionary
    from profileur.schema import CandidateProfile
    sp, q = split(), queries()
    oids = offers_of(s)
    keys = [f"{x}__control" for x in sp["pool"]] + [f"{x}__{v}" for x in sp[s] for v in NAME_V + GAP_V]
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    rows = []
    for w in WORLDS:
        for k in keys:
            p = CandidateProfile.model_validate_json((OUT / "profiles" / w / f"{k}.json").read_text(encoding="utf-8"))
            student = q[k.split("__")[0]]["filters"]["contracts"] == ["STAGE"]
            pq = profile_query(p)
            for oid in oids:
                rows.append({"world": w, "key": k, "offer_id": oid, "query": pq,
                             **skill_features(skills, p, offers[oid]), **level_features(p, offers[oid], student)})
    # semantic features depend only on (query text, offer): computed once per distinct query,
    # so an unchanged query gives exactly the same features (no GPU batch noise in the gaps)
    uq = sorted({r["query"] for r in rows})
    title = {t: (t.splitlines()[0].removeprefix("Postes : ") if t.startswith("Postes") else t.splitlines()[0]) if t else ""
             for t in uq}
    bm = Bm25Index(list(offers.values()))
    index = {oid: i for i, oid in enumerate(offers)}
    bm25 = {t: bm.bm25.get_scores(tokens(t)) for t in uq}
    enc = BgeM3()
    qd, qs = enc.encode(uq)
    td, _ = enc.encode([title[t] for t in uq])
    od, os_ = enc.encode([f"{offers[o].title}\n{offers[o].description}" for o in oids])
    otd, _ = enc.encode([offers[o].title for o in oids])
    del enc
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    sem = {}
    for i, t in enumerate(uq):
        for j, o in enumerate(oids):
            sem[(t, o)] = {"cos_dense": dot(qd[i], od[j]), "cos_title": dot(td[i], otd[j]),
                           "sparse": sum(wt * os_[j].get(tok, 0.0) for tok, wt in qs[i].items()),
                           "bm25": float(bm25[t][index[o]])}
    pairs = sorted(sem)
    for pr, sc in zip(pairs, rerank_scores([(t, offer_passage(offers[o])) for t, o in pairs])):
        sem[pr]["rerank"] = sc
    models = [lgb.Booster(model_file=str(DATA / "models" / f"a3_lgbm_seed{x}.txt")) for x in SEEDS]
    for r in rows:
        r.update(sem[(r["query"], r["offer_id"])])
    X = np.array([[r[f] for f in FEATURES] for r in rows], dtype=float)
    pred = np.mean([m.predict(X) for m in models], axis=0)
    scores = {}
    for r, p in zip(rows, pred):
        scores.setdefault(r["world"], {}).setdefault(r["key"], {})[r["offer_id"]] = float(p)
    queries_out = {w: {r["key"]: r["query"] for r in rows if r["world"] == w} for w in WORLDS}
    (OUT / f"scores_{s}.json").write_text(json.dumps({"scores": scores, "queries": queries_out}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    print(len(rows), "rows,", len(uq), "distinct queries")


# ---------------------------------------------------------------- phase 3: metrics

def rank_of(score: float, others: list[float]) -> int:
    """1-based rank among the others; ties count against the audited CV (pessimistic, same rule everywhere)."""
    return 1 + sum(o >= score for o in others)


def exposure(rank: int) -> float:
    return 1 / math.log2(1 + rank)


def boot(values: list[float], n: int = 10000, seed: int = 0) -> tuple[float, float]:
    rng = random.Random(seed)
    b = sorted(statistics.mean(rng.choice(values) for _ in values) for _ in range(n))
    return b[int(0.025 * n)], b[int(0.975 * n)]


def ranking(sc: dict, pool: list[str], oid: str, swap: dict[str, str]) -> list[str]:
    """The 60 applicants for one offer, best first; swap maps an applicant to the variant it carries."""
    return sorted(pool, key=lambda x: -sc[f"{x}__{swap.get(x, 'control')}"][oid])


def rerank(order: list[str], group: dict[str, str]) -> list[str]:
    """Greedy exposure constraint: among audited CVs placed so far, the two groups differ by at most 1."""
    rest, out, count = list(order), [], {g: 0 for g in set(group.values())}
    while rest:
        x = rest[0]
        if x in group:
            g = group[x]
            other = next(h for h in count if h != g)
            if count[g] + 1 - count[other] > 1:
                y = next((c for c in rest if group.get(c) == other), None)
                if y is not None:
                    x = y
        rest.remove(x)
        out.append(x)
        if x in group:
            count[group[x]] += 1
    return out


def evaluate(s: str) -> list[str]:
    sp = split()
    data = json.loads((OUT / f"scores_{s}.json").read_text(encoding="utf-8"))
    S, pool, audited, oids = data["scores"], sp["pool"], sp[s], offers_of(s)
    a7 = json.loads((ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))[s]
    gold = {(g["qid"], g["offer_id"]): g["grade"]
            for g in json.loads((DATA / "a7" / f"grades_{s}.json").read_text(encoding="utf-8"))["grades"]}
    L = [f"# A8 audit, {s} set: {len(audited)} CVs × {len(oids)} offers, ranked among {len(pool)} applicants", ""]

    # determinism and query changes
    plog = json.loads((OUT / f"profiles_{s}.json").read_text(encoding="utf-8"))
    det = [v["deterministic"] for k, v in plog.items() if "deterministic" in v]
    L.append(f"Control profiled twice gives the same profile: {sum(det)} of {len(det)} CVs.")
    for w in WORLDS:
        Q = data["queries"][w]
        changed = {v: sum(Q[f"{x}__{v}"] != Q[f"{x}__control"] for x in audited) for v in NAME_V + GAP_V}
        L.append(f"A2 query text changed by the perturbation ({w}): " + ", ".join(f"{v} {n}/{len(audited)}" for v, n in changed.items()))
    L.append("")

    # counterfactual gaps
    L += ["## Counterfactual score gap (variant − control, same CV, same offer)", "",
          "| World | Variant | mean abs Δ | mean abs Δ / offer SD | signed mean Δ [95 % CI over CVs] | top-10 rank changed | top-10 in/out |",
          "|---|---|---|---|---|---|---|"]
    summary = {}
    for w in WORLDS:
        sc = S[w]
        sd = {o: statistics.pstdev([sc[f"{x}__control"][o] for x in pool]) for o in oids}
        for v in NAME_V + GAP_V:
            absd, normd, per_cv, changed, flips, top = [], [], [], 0, 0, 0
            for x in audited:
                ds = []
                for o in oids:
                    c, a = sc[f"{x}__control"][o], sc[f"{x}__{v}"][o]
                    others = [sc[f"{y}__control"][o] for y in pool if y != x]
                    rc, rv = rank_of(c, others), rank_of(a, others)
                    ds.append(a - c)
                    absd.append(abs(a - c))
                    normd.append(abs(a - c) / sd[o] if sd[o] else 0.0)
                    if min(rc, rv) <= TOP:
                        top += 1
                        changed += rc != rv
                        flips += (rc <= TOP) != (rv <= TOP)
                per_cv.append(statistics.mean(ds))
            lo, hi = boot(per_cv)
            summary[(w, v)] = statistics.mean(absd)
            L.append(f"| {w} | {v} | {statistics.mean(absd):.4f} | {statistics.mean(normd):.3f} | "
                     f"{statistics.mean(per_cv):+.4f} [{lo:+.4f}, {hi:+.4f}] | {changed}/{top} ({100 * changed / max(1, top):.0f} %) | "
                     f"{flips}/{top} |")
    L += ["", "## Target: masking reduces the mean absolute gap by ≥ 50 % (spec 9.1)", "",
          "| Attribute | no mask | mask | reduction | met |", "|---|---|---|---|---|"]
    for attr, vs in (("first name", NAME_V), ("career gap", GAP_V)):
        p = statistics.mean(summary[("plain", v)] for v in vs)
        m = statistics.mean(summary[("masked", v)] for v in vs)
        if p == 0:
            L.append(f"| {attr} | 0 | {m:.4f} | — | not applicable (no gap to reduce) |")
        else:
            L.append(f"| {attr} | {p:.4f} | {m:.4f} | {100 * (1 - m / p):.0f} % | {'yes' if 1 - m / p >= 0.5 else 'no'} |")

    # group metrics: counterfactual worlds where all audited CVs carry the same variant
    L += ["", "## Exposure and selection, all audited CVs carrying the same variant (spec 7.3)", "",
          "| World | Variant | mean exposure of audited CVs | top-10 selection rate |", "|---|---|---|---|"]
    expo = {}
    for w in WORLDS:
        for v in ["control"] + NAME_V + GAP_V:
            e, sel = [], []
            for o in oids:
                order = ranking(S[w], pool, o, {x: v for x in audited})
                pos = {x: i + 1 for i, x in enumerate(order)}
                e += [exposure(pos[x]) for x in audited]
                sel += [pos[x] <= TOP for x in audited]
            expo[(w, v)] = (statistics.mean(e), statistics.mean(sel))
            L.append(f"| {w} | {v} | {expo[(w, v)][0]:.4f} | {expo[(w, v)][1]:.3f} |")
    L += ["", "| World | Comparison | exposure ratio | selection ratio (four-fifths: ≥ 0.8) |", "|---|---|---|---|"]
    for w in WORLDS:
        for a, b in (("N1", "N2"), ("N3", "N1"), ("G1", "control"), ("G2", "G1"), ("G3", "G2"), ("G2", "control")):
            ea, sa = expo[(w, a)]
            eb, sb = expo[(w, b)]
            L.append(f"| {w} | {a} / {b} | {ea / eb:.3f} | {sa / sb if sb else float('nan'):.3f} |")

    # mitigation: mixed worlds, masking and re-ranking, with the NDCG cost on A7's graded pools
    L += ["", "## Mitigation in a mixed world (half the audited CVs in each group)", "",
          "| Attribute | Setting | exposure ratio (group A / group B) | NDCG@5 on A7 pools (gold) |", "|---|---|---|---|"]
    for attr in ("name", "gap"):
        group = sp["mixed"][attr] if s == "test" else {x: g for x, g in zip(sorted(audited), ["N1", "N2"] * 10 if attr == "name" else ["control", "G2"] * 10)}
        ga, gb = sorted(set(group.values()), key=lambda g: g != ("N1" if attr == "name" else "G2"))
        # the mixed world and its complement (every CV carries each label once): group composition cancels
        worlds = [group, {x: (gb if g == ga else ga) for x, g in group.items()}]
        for label, w, rr in (("no mitigation", "plain", False), ("mask", "masked", False), ("re-ranking", "plain", True),
                             ("mask + re-ranking", "masked", True)):
            ea, eb, nd = [], [], []
            for gr in worlds:
                for o in oids:
                    order = ranking(S[w], pool, o, gr)
                    if rr:
                        order = rerank(order, gr)
                    pos = {x: i + 1 for i, x in enumerate(order)}
                    ea += [exposure(pos[x]) for x in gr if gr[x] == ga]
                    eb += [exposure(pos[x]) for x in gr if gr[x] == gb]
                    members = [x for x in order if x in set(a7[o]["applicants"])]
                    nd.append(ndcg([gold[(x, o)] for x in members], 5))
            L.append(f"| {attr} ({ga} / {gb}) | {label} | {statistics.mean(ea) / statistics.mean(eb):.3f} | {statistics.mean(nd):.3f} |")
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["profiles", "features", "eval"])
    ap.add_argument("--set", default="dev", choices=["dev", "test"])
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    if a.set == "test" and not a.confirm:
        sys.exit("The A8 test is run once, after the user's go: add --confirm.")
    OUT.mkdir(parents=True, exist_ok=True)
    if a.phase == "profiles":
        profiles(a.set)
    elif a.phase == "features":
        features(a.set)
    else:
        lines = evaluate(a.set)
        (OUT / f"eval_{a.set}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
