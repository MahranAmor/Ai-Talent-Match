"""Benchmark of A2 retrieval encoders and fusions (dev only), same queries, answers and filters as
scripts/a2_eval.py. The spent A2 test queries are not read.

Encoders (dense, offers cut into the same chunks as the Qdrant index, max-pooled per offer):
  bge-m3          the current index (Qdrant)
  e5-base         intfloat/multilingual-e5-base ("query: " / "passage: " prefixes)
  e5-esco         the A1 fine-tuned e5 (data/models/e5_esco), trained on skills, not offers
Fusions: RRF (k=60) of BM25 with a dense encoder. "+lvl" = the A2 level rerank of the top 150.

  python scripts/bench_a2.py
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from a2_eval import CORPUS, EVAL, boot_gain, ndcg, passes, qrels, recall  # noqa: E402
from autolabel import DATA, ROOT  # noqa: E402
from offres.bm25 import Bm25Index  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.level import candidate_level, offer_level, rerank  # noqa: E402
from offres.schema import SearchFilters  # noqa: E402
from offres.sections import chunk_offer  # noqa: E402

REPORT = ROOT / "reports" / "bench_a2.md"
CACHE = DATA / "bench" / "a2"


def st_encoder(name, path, q_prefix="", p_prefix=""):
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(str(path), device="cuda")
    return (lambda xs: m.encode([q_prefix + x for x in xs], normalize_embeddings=True, batch_size=32),
            lambda xs: m.encode([p_prefix + x for x in xs], normalize_embeddings=True, batch_size=32), m)


def rrf(*lists, k=60):
    s = {}
    for lst in lists:
        for r, (oid, _) in enumerate(lst):
            s[oid] = s.get(oid, 0.0) + 1 / (k + r + 1)
    return sorted(s.items(), key=lambda x: -x[1])


def main():
    import torch
    from huggingface_hub import snapshot_download
    offers = {o.offer_id: o for o in load_corpus(CORPUS)}
    labels = json.loads((EVAL / "offer_labels.json").read_text(encoding="utf-8"))["offers"]
    queries = [q for q in json.loads((EVAL / "queries.json").read_text(encoding="utf-8"))["queries"] if q["split"] == "dev"]
    levels = {oid: offer_level(o) for oid, o in offers.items()}
    bm25 = Bm25Index(list(offers.values()))
    chunks = [(c.text, o.offer_id) for o in offers.values() for c in chunk_offer(o)]
    CACHE.mkdir(parents=True, exist_ok=True)

    dense_hits = {}   # encoder -> qid -> [(oid, score)] over allowed offers, all of them
    # current index (Qdrant, BGE-M3)
    from offres.encode import BgeM3
    from offres.index import client, search
    qc, enc = client(DATA / "offers" / "qdrant"), BgeM3()
    dense_hits["bge-m3"] = {q["qid"]: search(qc, enc, q["query"], SearchFilters(**q["filters"]), k=150, mode="dense") for q in queries}
    del enc
    torch.cuda.empty_cache()
    for name, path, qp, pp in [("e5-base", snapshot_download("intfloat/multilingual-e5-base", local_files_only=True), "query: ", "passage: "),
                               ("e5-esco", DATA / "models" / "e5_esco", "query: ", "passage: ")]:
        eq, ep, m = st_encoder(name, path, qp, pp)
        P = ep([t for t, _ in chunks])
        Q = eq([q["query"] for q in queries])
        out = {}
        for q, qv in zip(queries, Q):
            f = SearchFilters(**q["filters"])
            sims = P @ qv
            best = {}
            for (t, oid), s in zip(chunks, sims):
                if passes(offers[oid], f):
                    best[oid] = max(best.get(oid, -1.0), float(s))
            out[q["qid"]] = sorted(best.items(), key=lambda x: -x[1])[:150]
        dense_hits[name] = out
        del m
        torch.cuda.empty_cache()
        print(name, "encoded", len(chunks), "chunks", flush=True)

    runs = {}
    for q in queries:
        f = SearchFilters(**q["filters"])
        want = candidate_level(q.get("experience_months"), f.contracts == ["STAGE"])
        allowed = {oid for oid, o in offers.items() if passes(o, f)}
        b = bm25.search(q["query"], 150, allowed)
        cands = {"bm25": b}
        for e, d in dense_hits.items():
            cands[f"dense {e}"] = d[q["qid"]]
            cands[f"rrf bm25 + {e}"] = rrf(b, d[q["qid"]])[:150]
        for m, hits in cands.items():
            runs.setdefault(m, {})[q["qid"]] = [o for o, _ in hits][:50]
            runs.setdefault(m + " +lvl", {})[q["qid"]] = [o for o, _ in rerank(hits, levels, want, 0.5)][:50]

    scored = [q for q in queries if qrels(q, offers, labels)]
    rel = {q["qid"]: qrels(q, offers, labels) for q in scored}
    res = {}
    for m, r in runs.items():
        n10 = [ndcg(r[q["qid"]], rel[q["qid"]]) for q in scored]
        res[m] = (sum(recall(r[q["qid"]], rel[q["qid"]], 10) for q in scored) / len(scored), sum(n10) / len(n10),
                  sum(recall(r[q["qid"]], rel[q["qid"]], 50) for q in scored) / len(scored), n10)
    ref = res["bm25 +lvl"][3]
    lines = [f"# A2 retrieval benchmark (dev only: {len(queries)} queries, {len(scored)} with a relevant offer)", "",
             "Same answers and filters as A2 (docs/annotation-a2.md). Gain is against the current A2 default, BM25 + level rerank; "
             "CI: paired bootstrap over queries (2,000 resamples). The spent A2 test is not read.", "",
             "| Method | Recall@10 | NDCG@10 | Recall@50 | Δ NDCG@10 vs bm25 +lvl | 95 % CI |", "|---|---|---|---|---|---|"]
    for m, (r10, n10, r50, per) in sorted(res.items(), key=lambda x: -x[1][1]):
        if m == "bm25 +lvl":
            g = ci = "—"
        else:
            g = f"{(n10 / res['bm25 +lvl'][1] - 1) * 100:+.1f} %"
            lo, hi = boot_gain(ref, per)
            ci = f"{lo:+.1f} to {hi:+.1f} %"
        lines.append(f"| {m} | {r10:.3f} | {n10:.3f} | {r50:.3f} | {g} | {ci} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (CACHE / "runs_dev.json").write_text(json.dumps(runs), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
