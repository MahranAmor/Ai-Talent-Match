"""Stage 4 reranking: does a cross-encoder on the 20 best dense concepts help? (reports/stage4_rerank.md)

Reranker: BAAI/bge-reranker-v2-m3 (multilingual). It reads the mention with either the concept's
English label ("label") or the label and the first sentence of its description ("desc", what
profileur.link_esco uses). Final score: alpha * reranker + (1 - alpha) * dense similarity; the
"not in ESCO" threshold applies to it. Exact matches are not reranked.
alpha and the threshold are chosen on the TechWolf calibration half (best end-to-end accuracy) and
reported on the TechWolf evaluation half and the CV set (development data: it was used to fix
stage 4). Pair scores are cached in data/esco/eval/rerank_cache.pkl (scoring takes hours on a CPU).
The chosen setting is saved under "reranker" in data/models/esco_link.json, still disabled.
"""
import json
import pickle
import time
from pathlib import Path

from autolabel import DATA
from eval_link import load_queries, metrics, ranking
from profileur.link_esco import DEFAULT_MODEL, EscoLinker

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "stage4_rerank.md"
CONFIG = DATA / "models" / "esco_link.json"
CACHE = DATA / "esco" / "eval" / "rerank_cache.pkl"
MODEL, K = "BAAI/bge-reranker-v2-m3", 20
ALPHAS = [1.0, 0.7, 0.5, 0.3]
GRID = [round(0.30 + 0.01 * i, 2) for i in range(66)]


def main() -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    path = DATA / "esco" / "esco_skills.jsonl"
    linker = EscoLinker(path, DATA / "models", DEFAULT_MODEL)
    docs = {"label": [label for _, label in linker.concepts],
            "desc": EscoLinker(path, DATA / "models", DEFAULT_MODEL, rerank_text="desc").rerank_texts}
    tw, _ = load_queries(linker)
    items = [(m, g, h) for m, _, g, h in tw]
    pool = json.loads((DATA / "esco" / "eval" / "cv_link_pool.json").read_text(encoding="utf-8"))
    gold = json.loads((DATA / "esco" / "eval" / "cv_link_gold.json").read_text(encoding="utf-8"))
    index = {u.rsplit("/", 1)[-1]: j for j, (u, _) in enumerate(linker.concepts)}
    for m in pool:
        g = gold[m["id"]]
        if g["answer"] != "not_skill":
            items.append((m["mention"], [index[c] for c in g.get("concepts", [])] or None, "cv"))
    ranks = ranking(linker, [x[0] for x in items])
    dense = linker.candidates([x[0] for x in items], k=K)

    cache = pickle.load(CACHE.open("rb")) if CACHE.exists() else {}
    todo = list(dict.fromkeys((m, docs[v][j]) for v in docs for (m, _, _), (_, _, exact), c in zip(items, ranks, dense)
                              if not exact for j, _ in c if (m, docs[v][j]) not in cache))
    if todo:
        from sentence_transformers import CrossEncoder
        ce, t = CrossEncoder(MODEL, max_length=128), time.time()
        for b in range(0, len(todo), 256):
            chunk = todo[b:b + 256]
            cache.update(zip(chunk, map(float, ce.predict(chunk, batch_size=32))))
            pickle.dump(cache, CACHE.open("wb"))
            print(f"{b + len(chunk)}/{len(todo)} pairs, {time.time() - t:.0f}s", flush=True)

    def build(variant, alpha):
        out = []
        for (m, g, h), (order, s, exact), c in zip(items, ranks, dense):
            if exact or variant is None:
                out.append((h, (g, order, s, exact)))
                continue
            sc = sorted(((j, alpha * cache[(m, docs[variant][j])] + (1 - alpha) * d) for j, d in c), key=lambda x: -x[1])
            top = {j for j, _ in sc}
            out.append((h, (g, [j for j, _ in sc] + [j for j in order if j not in top], sc[0][1], False)))
        return out

    rows, best = [], None
    for variant, alpha in [(None, 0.0)] + [(v, a) for v in docs for a in ALPHAS]:
        b = build(variant, alpha)
        part = lambda h: [x for hh, x in b if hh == h]
        th = config["nil_threshold"] if variant is None else max(GRID, key=lambda t: metrics(part("calibration"), t)["end_to_end"])
        cal = metrics(part("calibration"), th)["end_to_end"]
        ev, cv = metrics(part("evaluation"), th), metrics(part("cv"), th)
        rows.append((variant, alpha, th, ev, cv))
        if variant and (best is None or cal > best[0]):
            best = (cal, variant, alpha, th)
    _, bv, ba, bt = best
    config["reranker"] = {"model": MODEL, "encoder": DEFAULT_MODEL, "text": bv, "alpha": ba, "k": K, "nil_threshold": bt,
                          "enabled": config.get("reranker", {}).get("enabled", False)}
    CONFIG.write_text(json.dumps(config, indent=1), encoding="utf-8")

    n_ev = sum(h == "evaluation" for _, _, h in items)
    n_cv = sum(h == "cv" for _, _, h in items)
    lines = ["# Stage 4: cross-encoder reranking", "",
             f"{MODEL} rescores the {K} best dense concepts (exact matches are kept). Score = alpha * reranker +",
             "(1 - alpha) * dense similarity. alpha and threshold chosen on the TechWolf calibration half; reported on the",
             f"TechWolf evaluation half ({n_ev} mentions, never used for a choice) and the CV set ({n_cv} skills, development data).", "",
             "| Concept text | alpha | Threshold | TW eval acc@1 | TW eval acc@5 | TW eval NIL F1 | TW eval end-to-end | CV acc@1 | CV acc@5 | CV NIL F1 | CV end-to-end |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for v, a, th, ev, cv in rows:
        name = "none (dense only)" if v is None else v
        lines.append(f"| {name} | {a} | {th} | {ev['acc@1']:.3f} | {ev['acc@5']:.3f} | {ev['nil_f1']:.3f} | {ev['end_to_end']:.3f} "
                     f"| {cv['acc@1']:.3f} | {cv['acc@5']:.3f} | {cv['nil_f1']:.3f} | {cv['end_to_end']:.3f} |")
    lines += ["", f"Chosen on the calibration half: **{bv}, alpha {ba}, threshold {bt}**. Saved to esco_link.json under",
              "\"reranker\", **disabled by default**: about 11 pairs per second on this CPU (2-4 minutes per CV); turn it",
              "on with `profile_cv.py --rerank` or `Profiler.load(..., rerank=True)`."]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
