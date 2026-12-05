"""Fresh sealed test of the model benchmark (reports/bench_choices.md): A2 current vs chosen, run once.

24 fresh profiles (data/fresh, P101-P124) -> A1 (frozen) -> query + filters as in a2_build_queries.py ->
BM25 + level rerank (current) and RRF BM25 + e5-esco + level rerank (chosen). Relevance from the existing
offer labels, as in a2_eval.py. Writes reports/bench_fresh.md. Refuses to run twice.

  python scripts/bench_fresh.py --confirm
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a2_eval import CORPUS, EVAL, boot_gain, ndcg, passes, qrels, recall  # noqa: E402
from autolabel import DATA, ROOT  # noqa: E402
from bench_a2 import rrf, st_encoder  # noqa: E402

FRESH = DATA / "fresh"
OUT = DATA / "bench" / "fresh"
REPORT = ROOT / "reports" / "bench_fresh.md"
COUNTRY = {"TN": "Tunisia", "FR": "France"}
OTHER_CONTRACTS = ["CDI", "CDD", "ALTERNANCE", "FREELANCE", "AUTRE"]


def build_queries():
    from offres.query import profile_query
    from profileur.profile import Profiler
    roster = sorted(json.loads((FRESH / "data" / "roster.json").read_text(encoding="utf-8")), key=lambda r: r["id"])
    profiler = Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")
    out = []
    for i, p in enumerate(roster):
        lang = "en" if i % 2 == 0 else "fr"
        pdf = next((FRESH / "output" / lang).glob(f"{p['id']}_*.pdf"))
        prof = profiler.profile(pdf, date(2026, 12, 5))
        (OUT / "profiles").mkdir(parents=True, exist_ok=True)
        (OUT / "profiles" / f"{p['id']}.json").write_text(prof.model_dump_json(), encoding="utf-8")
        filters = {"countries": [COUNTRY[p["country"]]] if p["country"] in COUNTRY else [],
                   "contracts": ["STAGE"] if p["seniority"] == "student" else OTHER_CONTRACTS}
        out.append({"qid": f"F{p['id']}", "profile_id": p["id"], "cv_lang": lang, "domain": p["domain"],
                    "seniority": p["seniority"], "query": profile_query(prof), "filters": filters,
                    "experience_months": prof.mois_experience_total})
        print(out[-1]["qid"], lang, flush=True)
    del profiler
    return out


def main():
    if "--confirm" not in sys.argv:
        sys.exit("The fresh test is scored once: pass --confirm.")
    if REPORT.exists():
        sys.exit(f"{REPORT} exists: the fresh test was already run.")
    import torch
    from offres.bm25 import Bm25Index
    from offres.importer import load_corpus
    from offres.level import candidate_level, offer_level, rerank
    from offres.schema import SearchFilters
    from offres.sections import chunk_offer
    OUT.mkdir(parents=True, exist_ok=True)
    queries = build_queries()
    (OUT / "queries.json").write_text(json.dumps(queries, ensure_ascii=False, indent=1), encoding="utf-8")
    torch.cuda.empty_cache()

    offers = {o.offer_id: o for o in load_corpus(CORPUS)}
    labels = json.loads((EVAL / "offer_labels.json").read_text(encoding="utf-8"))["offers"]
    levels = {oid: offer_level(o) for oid, o in offers.items()}
    bm25 = Bm25Index(list(offers.values()))
    chunks = [(c.text, o.offer_id) for o in offers.values() for c in chunk_offer(o)]
    eq, ep, m = st_encoder("e5-esco", DATA / "models" / "e5_esco", "query: ", "passage: ")
    P, Q = ep([t for t, _ in chunks]), eq([q["query"] for q in queries])

    runs = {"current: bm25 +lvl": {}, "chosen: rrf bm25 + e5-esco +lvl": {}}
    for q, qv in zip(queries, Q):
        f = SearchFilters(**q["filters"])
        want = candidate_level(q.get("experience_months"), f.contracts == ["STAGE"])
        allowed = {oid for oid, o in offers.items() if passes(o, f)}
        b = bm25.search(q["query"], 150, allowed)
        best = {}
        for (t, oid), s in zip(chunks, P @ qv):
            if oid in allowed:
                best[oid] = max(best.get(oid, -1.0), float(s))
        d = sorted(best.items(), key=lambda x: -x[1])[:150]
        runs["current: bm25 +lvl"][q["qid"]] = [o for o, _ in rerank(b, levels, want, 0.5)][:50]
        runs["chosen: rrf bm25 + e5-esco +lvl"][q["qid"]] = [o for o, _ in rerank(rrf(b, d)[:150], levels, want, 0.5)][:50]

    scored = [q for q in queries if qrels(q, offers, labels)]
    rel = {q["qid"]: qrels(q, offers, labels) for q in scored}
    res = {}
    for name, r in runs.items():
        n10 = [ndcg(r[q["qid"]], rel[q["qid"]]) for q in scored]
        res[name] = (sum(recall(r[q["qid"]], rel[q["qid"]], 10) for q in scored) / len(scored), sum(n10) / len(n10),
                     sum(recall(r[q["qid"]], rel[q["qid"]], 50) for q in scored) / len(scored), n10)
    (cur, new) = res.values()
    lo, hi = boot_gain(cur[3], new[3])
    gain = (new[1] / cur[1] - 1) * 100
    lines = [f"# Fresh sealed test, A2 (run once on {date.today()})", "",
             f"{len(queries)} fresh profiles (P101–P124), {len(scored)} with at least one relevant offer. Choices frozen in "
             "reports/bench_choices.md before this run. Relevance from the existing offer labels (docs/annotation-a2.md).", "",
             "| Configuration | Recall@10 | NDCG@10 | Recall@50 |", "|---|---|---|---|"]
    lines += [f"| {k} | {v[0]:.3f} | {v[1]:.3f} | {v[2]:.3f} |" for k, v in res.items()]
    verdict = "the change holds: adopt it" if lo > 0 else "the interval includes zero: the change is not adopted"
    lines += ["", f"Gain in NDCG@10: {gain:+.1f} % (95 % CI {lo:+.1f} to {hi:+.1f} %, paired bootstrap over queries). "
              f"Decision rule from reports/bench_choices.md: {verdict}."]
    (OUT / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
