"""Variants of the occupation rerank on the dev title set (Adam's review, point 5: data/AI titles went to
"ICT intelligent systems designer", an occupation with 57 optional skills that wins on any AI-heavy CV).
Development data only (the title set chose the current weight); prints acc@1, ISCO 3 and 4 digits.

  python scripts/eval_titles_variants.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autolabel import DATA  # noqa: E402
from profileur.link_esco import EscoLinker, resolve_model  # noqa: E402


def main():
    pool = json.loads((DATA / "esco" / "eval" / "title_pool.json").read_text(encoding="utf-8"))
    gold = json.loads((DATA / "esco" / "eval" / "title_gold.json").read_text(encoding="utf-8"))
    config = json.loads((DATA / "models" / "esco_link.json").read_text(encoding="utf-8"))
    path = DATA / "esco" / "esco_occupations.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    enc = resolve_model(config["model"], DATA / "models")
    linker = EscoLinker(path, DATA / "models", enc)
    index = {u: j for j, (u, _) in enumerate(linker.concepts)}
    code_of = {r["uri"]: r["code"] for r in rows}
    related = {index[r["uri"]]: (set(r["essential_skills"]), set(r["optional_skills"])) for r in rows}
    sl = EscoLinker(DATA / "esco" / "esco_skills.jsonl", DATA / "models", enc, threshold=config["nil_threshold"])
    names = sorted({s for t in pool for s in t["cv_skills"]})
    uri_of = {r.mention: r.esco_uri for r in sl.link(names) if r.esco_uri}
    items = [(t, {uri_of[s] for s in t["cv_skills"] if s in uri_of}) for t in pool if gold[t["id"]] != "not_title" and t["query"]]
    cands = linker.candidates([t["query"] for t, _ in items], k=20)
    exact = [linker.exact_match(t["query"]) for t, _ in items]

    def run(bonus):
        n = a1 = i3 = i4 = 0
        for (t, sk), cs, ex in zip(items, cands, exact):
            pool_ = ([(ex, 1.0)] if ex is not None else []) + [(j, s) for j, s in cs if j != ex]
            j = max(pool_, key=lambda it: it[1] + bonus(sk, *related.get(it[0], (set(), set())), top=pool_[0][1], s=it[1]))[0]
            c, g = code_of[linker.concepts[j][0]], gold[t["id"]]
            n += 1; a1 += c in g; i3 += c[:3] in {x[:3] for x in g}; i4 += c[:4] in {x[:4] for x in g}
        return f"acc@1 {a1/n:.3f}  isco3 {i3/n:.3f}  isco4 {i4/n:.3f}  (n={n})"

    V = {
        "current w.12 opt.5 cap3": lambda sk, e, o, **k: 0.12 * min(3, len(sk & e) + 0.5 * len(sk & o)),
        "w.12 opt.25 cap3": lambda sk, e, o, **k: 0.12 * min(3, len(sk & e) + 0.25 * len(sk & o)),
        "w.12 opt0 cap3": lambda sk, e, o, **k: 0.12 * min(3, len(sk & e)),
        "w.12 opt.5 cap2": lambda sk, e, o, **k: 0.12 * min(2, len(sk & e) + 0.5 * len(sk & o)),
        "w.08 opt.5 cap3": lambda sk, e, o, **k: 0.08 * min(3, len(sk & e) + 0.5 * len(sk & o)),
        "w.12 opt.5 cap3 /sqrt(size/20)": lambda sk, e, o, **k: 0.12 * min(3, (len(sk & e) + 0.5 * len(sk & o)) / max(1, ((len(e) + 0.5 * len(o)) / 20) ** 0.5)),
        "w.12 opt.5 cap3 /log2(size)": lambda sk, e, o, **k: 0.12 * min(3, (len(sk & e) + 0.5 * len(sk & o)) * 5 / max(5, __import__('math').log2(1 + len(e) + 0.5 * len(o)) * 1.0) / 1.0) if False else 0.12 * min(3, (len(sk & e) + 0.5 * len(sk & o)) * 5.0 / max(5.0, __import__('math').log2(1 + len(e) + 0.5 * len(o)))),
    }
    for name, f in V.items():
        print(f"{name:40s} {run(f)}")


if __name__ == "__main__":
    main()
