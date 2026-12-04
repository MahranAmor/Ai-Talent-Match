"""A3 features for every graded pair (data/offers/a3/pairs.json) -> data/offers/a3/features.json.

The semantic features are computed in batches here: BGE-M3 dense and sparse (profile query against
the whole offer), dense cosine of the candidate's job titles against the offer title, BM25 over the
corpus, and the bge-reranker-v2-m3 cross-encoder (profile query against title + missions + profile).
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from offres.bm25 import Bm25Index, tokens  # noqa: E402
from offres.features import level_features, skill_features  # noqa: E402
from offres.importer import load_corpus  # noqa: E402
from offres.query import profile_query  # noqa: E402
from offres.schema import SearchFilters  # noqa: E402
from offres.sections import split_sections  # noqa: E402
from profileur.entities import SkillDictionary  # noqa: E402
from profileur.schema import CandidateProfile  # noqa: E402

A3 = DATA / "offers" / "a3"
RERANKER = "BAAI/bge-reranker-v2-m3"


def rerank_scores(pairs: list[tuple[str, str]], batch: int = 8) -> list[float]:
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    path = snapshot_download(RERANKER, local_files_only=True)
    from offres.encode import gpu_or_fail
    dev = gpu_or_fail()
    tok = AutoTokenizer.from_pretrained(path)
    model = AutoModelForSequenceClassification.from_pretrained(
        path, dtype=torch.float16 if dev == "cuda" else torch.float32).to(dev).eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(pairs), batch):
            enc = tok(pairs[i:i + batch], padding=True, truncation=True, max_length=1024, return_tensors="pt").to(dev)
            out += model(**enc).logits.view(-1).float().cpu().tolist()
    del model
    torch.cuda.empty_cache()
    return out


def offer_passage(o) -> str:
    secs = dict(split_sections(o.description))
    body = "\n".join(secs[s] for s in ("missions", "profil") if secs.get(s)) or o.description
    return f"{o.title} — {o.company}\n{body}"


def main():
    t0 = time.time()
    pairs = json.loads((A3 / "pairs.json").read_text(encoding="utf-8"))["pairs"]
    offers = {o.offer_id: o for o in load_corpus(DATA / "offers" / "corpus_2026-12-02.jsonl")}
    queries = {q["qid"]: q for q in json.loads((DATA / "offers" / "eval" / "queries.json").read_text(encoding="utf-8"))["queries"]}
    profiles = {qid: CandidateProfile.model_validate_json((DATA / "offers" / "eval" / "profiles" / f"{qid}.json").read_text(encoding="utf-8"))
                for qid in {p["qid"] for p in pairs}}
    pq = {qid: profile_query(p) for qid, p in profiles.items()}
    titles = {qid: (q.splitlines()[0].removeprefix("Postes : ") if q.startswith("Postes") else q.splitlines()[0]) for qid, q in pq.items()}
    skills = SkillDictionary.load(DATA / "models" / "skills.json")

    rows = []
    for p in pairs:
        prof, o = profiles[p["qid"]], offers[p["offer_id"]]
        f = SearchFilters(**queries[p["qid"]]["filters"])
        rows.append({**p, **skill_features(skills, prof, o), **level_features(prof, o, f.contracts == ["STAGE"])})

    bm = Bm25Index(list(offers.values()))
    index = {oid: i for i, oid in enumerate(offers)}
    for qid in pq:
        s = bm.bm25.get_scores(tokens(pq[qid]))
        for r in rows:
            if r["qid"] == qid:
                r["bm25"] = float(s[index[r["offer_id"]]])

    from offres.encode import BgeM3
    enc = BgeM3()
    qids, oids = sorted(pq), sorted({p["offer_id"] for p in pairs})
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
    scores = rerank_scores([(pq[r["qid"]], offer_passage(offers[r["offer_id"]])) for r in rows])
    for r, s in zip(rows, scores):
        r["rerank"] = s
    (A3 / "features.json").write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} pairs, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
