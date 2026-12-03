"""A2 evaluation: Recall@10, NDCG@10 (and Recall@50, the pre-selection size) against the BM25 baseline.

Answers per query come from the per-offer grades (docs/annotation-a2.md). Every method gets the same
filters (BM25 by restricting its candidates). Test queries need --open-test and are scored once.

  python scripts/a2_eval.py --split dev --methods bm25,dense,sparse,hybrid[,agent][,hybrid+lvl,agent+lvl]

"<method>+lvl" retrieves 150 offers and reranks them by level (offres.level) before keeping 50.
"""
import argparse
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA, ROOT  # noqa: E402
from offres.bm25 import Bm25Index  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.level import candidate_level, offer_level, rerank  # noqa: E402
from offres.schema import JobOffer, SearchFilters  # noqa: E402

EVAL = DATA / "offers" / "eval"
CORPUS = DATA / "offers" / "corpus_2026-12-02.jsonl"
LEVEL_OK = {  # query seniority -> {offer level: grade change}
    "student": {"stage": 0},
    "junior": {"junior": 0, "mid": -1},
    "mid": {"mid": 0, "junior": -1, "senior": -1},
    "senior": {"senior": 0, "mid": -1},
}


def passes(o: JobOffer, f: SearchFilters) -> bool:
    return ((not f.countries or (o.country or "") in f.countries) and (not f.contracts or o.contract in f.contracts)
            and (not f.remote or o.remote in f.remote) and (not f.posted_after or (o.posted_on and o.posted_on >= f.posted_after)))


def qrels(q: dict, offers: dict[str, JobOffer], labels: dict) -> dict[str, int]:
    f = SearchFilters(**q["filters"])
    out = {}
    for oid, lab in labels.items():
        g = lab["domains"].get(q["domain"], 0)
        if g and passes(offers[oid], f) and lab["level"] in LEVEL_OK[q["seniority"]]:
            g += LEVEL_OK[q["seniority"]][lab["level"]]
            if g > 0:
                out[oid] = g
    return out


def ndcg(ranked: list[str], rel: dict[str, int], k: int = 10) -> float:
    dcg = sum((2 ** rel.get(o, 0) - 1) / math.log2(i + 2) for i, o in enumerate(ranked[:k]))
    ideal = sorted(rel.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def recall(ranked: list[str], rel: dict[str, int], k: int) -> float:
    return len(set(ranked[:k]) & set(rel)) / len(rel) if rel else 0.0


def boot_gain(base: list[float], new: list[float], n: int = 2000, seed: int = 2026) -> tuple[float, float]:
    """95 % interval of the relative NDCG gain, resampling the queries with their pairs kept."""
    import random
    rng, gains = random.Random(seed), []
    for _ in range(n):
        idx = [rng.randrange(len(base)) for _ in base]
        b = sum(base[i] for i in idx)
        gains.append((sum(new[i] for i in idx) / b - 1) * 100 if b else 0.0)
    gains.sort()
    return gains[int(0.025 * n)], gains[int(0.975 * n) - 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--methods", default="bm25,dense,sparse,hybrid")
    ap.add_argument("--open-test", action="store_true")
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--penalty", type=float, default=0.5)
    args = ap.parse_args()
    marker = EVAL / "TEST_OPENED.json"
    if args.split == "test":
        if not args.open_test:
            sys.exit("the test queries are scored once, at the end: pass --open-test")
        if marker.exists():
            sys.exit(f"the A2 test set was already opened ({marker}); it is spent")
        marker.write_text(json.dumps({"opened": datetime.now().isoformat(timespec="seconds"), "methods": args.methods}))

    offers = {o.offer_id: o for o in load_corpus(CORPUS)}
    labels = json.loads((EVAL / "offer_labels.json").read_text(encoding="utf-8"))["offers"]
    queries = [q for q in json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"] if q["split"] == args.split]
    methods = args.methods.split(",")
    bm25 = Bm25Index(list(offers.values()))
    qc = enc = graph = None
    if {m.split("+")[0] for m in methods} - {"bm25"}:
        from offres.encode import BgeM3
        from offres.index import client
        qc, enc = client(DATA / "offers" / "qdrant"), BgeM3()
    bases = {m.split("+")[0] for m in methods}
    if "agent" in bases:
        from offres.agent import build
        graph = build(qc, enc, {o.offer_id: f"{o.title} — {o.company}" for o in offers.values()}, k=150, model=args.model)
    levels = {oid: offer_level(o) for oid, o in offers.items()}

    runs = {m: {} for m in methods}
    secs = {m: [] for m in methods}
    traces, agent_hits, agent_secs = {}, {}, {}
    for q in queries:
        f = SearchFilters(**q["filters"])
        want = candidate_level(q.get("experience_months"), f.contracts == ["STAGE"])
        for m in methods:
            t = time.time()
            base, lvl = m.split("+")[0], m.endswith("+lvl")
            k = 150 if lvl else 50
            if base == "bm25":
                allowed = {oid for oid, o in offers.items() if passes(o, f)}
                hits = bm25.search(q["query"], k, allowed)
            elif base == "agent":  # one agent run per query, shared by agent and agent+lvl
                if q["qid"] not in traces:
                    st = graph.invoke({"profile": q["query"], "filters": f, "trace": []})
                    traces[q["qid"]], agent_hits[q["qid"]] = st["trace"], st["ranked"]
                    agent_secs[q["qid"]] = time.time() - t
                hits = agent_hits[q["qid"]]
                t = time.time() - agent_secs[q["qid"]]  # a shared run still costs its full time
            else:
                from offres.index import search
                hits = search(qc, enc, q["query"], f, k=k, mode=base)
            if lvl:
                hits = rerank(hits, levels, want, args.penalty)
            ranked = [o for o, _ in hits][:50]
            secs[m].append(time.time() - t)
            runs[m][q["qid"]] = ranked

    scored = [q for q in queries if qrels(q, offers, labels)]
    rows = {}
    for m in methods:
        r10 = [recall(runs[m][q["qid"]], qrels(q, offers, labels), 10) for q in scored]
        r50 = [recall(runs[m][q["qid"]], qrels(q, offers, labels), 50) for q in scored]
        n10 = [ndcg(runs[m][q["qid"]], qrels(q, offers, labels)) for q in scored]
        lat = sorted(secs[m])
        rows[m] = {"recall@10": sum(r10) / len(r10), "ndcg@10": sum(n10) / len(n10), "recall@50": sum(r50) / len(r50),
                   "p50_s": lat[len(lat) // 2], "per_query": {q["qid"]: [a, b] for q, a, b in zip(scored, r10, n10)}}
    base = rows.get("bm25")
    lines = [f"# A2 {args.split}: {len(queries)} queries, {len(scored)} with at least one relevant offer", "",
             "| Method | Recall@10 | NDCG@10 | Recall@50 | vs BM25 (NDCG@10) | 95 % CI of the gain | p50 latency |",
             "|---|---|---|---|---|---|---|"]
    for m, r in rows.items():
        gain = ci = "—"
        if base and m != "bm25":
            gain = f"{(r['ndcg@10'] / base['ndcg@10'] - 1) * 100:+.1f} %"
            lo, hi = boot_gain([base["per_query"][q["qid"]][1] for q in scored], [r["per_query"][q["qid"]][1] for q in scored])
            ci = f"{lo:+.1f} to {hi:+.1f} %"
        lines.append(f"| {m} | {r['recall@10']:.3f} | {r['ndcg@10']:.3f} | {r['recall@50']:.3f} | {gain} | {ci} | {r['p50_s']:.2f} s |")
    lines += ["", "Gain = mean NDCG@10 of the method / mean NDCG@10 of BM25 - 1. CI: paired bootstrap over queries "
              "(2,000 resamples, seed 2026). Latency includes the LLM calls for the agent variants."]
    print("\n".join(lines))
    out = EVAL / "runs"
    out.mkdir(exist_ok=True)
    stamp = f"{args.split}_{datetime.now():%Y%m%d_%H%M}"
    (out / f"{stamp}.json").write_text(json.dumps({"runs": runs, "scores": rows, "agent_traces": traces}, ensure_ascii=False), encoding="utf-8")
    (ROOT / "reports" / f"a2_{args.split}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
