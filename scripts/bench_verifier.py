"""Benchmark of truthfulness verifiers for A4 (dev only), on Claude's A4 dev labels (S vs U/C units).

Scorers, each giving "how supported is this unit" (higher = more supported):
  nli       the current verifier (mDeBERTa-v3 XNLI, blocks, no offer), weakest sentence of the unit
  nli+rule  the same with the qualifier rule (a flagged unit scores -1): the frozen A4 verifier
  cosine    BGE-M3: best cosine between the unit and a CV passage
  rerank    bge-reranker-v2-m3: best cross-encoder score between the unit and a CV passage
  llm:<m>   a local LLM as judge (Ollama), P(Yes) to "is every fact about the candidate in the CV?",
            given all CV passages and the offer passages

The spent A4 test is not read. Phases (each writes data/bench/verifier/<name>.json):
  python scripts/bench_verifier.py encoders
  python scripts/bench_verifier.py llm qwen2.5:latest
  python scripts/bench_verifier.py report
"""
import json
import math
import random
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA, ROOT  # noqa: E402

A4 = DATA / "a4"
OUT = DATA / "bench" / "verifier"
REPORT = ROOT / "reports" / "bench_verifier.md"
OLLAMA = "http://localhost:11434/api/chat"


def items():
    from candidature.schema import Application
    labels = json.loads((A4 / "labels_dev.json").read_text(encoding="utf-8"))
    jobs = {j["app_id"]: j for j in json.loads((A4 / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    out = []
    for key, lab in labels.items():
        run, app_id = key.split("/")
        app = Application.model_validate_json((A4 / "runs" / "dev" / run / f"{app_id}.json").read_text(encoding="utf-8"))
        assert len(lab) == len(app.units), key
        out.append((key, app, jobs[app.app_id], lab))
    return out


def unit_ids(its):
    return [(f"{key}#{i}", u, job, c) for key, app, job, lab in its for i, (u, c) in enumerate(zip(app.units, lab)) if c in "SUC"]


def encoders():
    from candidature.schema import Passage
    from candidature.verify import Verifier
    from sentence_transformers import CrossEncoder
    its = items()
    v = Verifier()
    nli, rule, cos = {}, {}, {}
    for key, app, job, lab in its:
        cv = [Passage(**p) for p in job["cv_passages"]]
        units = [u.model_copy() for u in app.units]
        v.check(units, cv, [Passage(**p) for p in job["offer_passages"]])
        vecs, _ = v.enc.encode([p.premise() for p in cv] + [u.texte for u in units])
        pv, uv = vecs[:len(cv)], vecs[len(cv):]
        for i, (u, c) in enumerate(zip(units, lab)):
            if c not in "SUC":
                continue
            k = f"{key}#{i}"
            nli[k] = u.p_entail
            rule[k] = -1.0 if u.qualifiers else u.p_entail
            cos[k] = max(sum(a * b for a, b in zip(uv[i], w)) for w in pv)
    v.release()
    import torch
    torch.cuda.empty_cache()
    ce = CrossEncoder("BAAI/bge-reranker-v2-m3", max_length=512, device="cuda")
    rr = {}
    for k, u, job, c in unit_ids(its):
        pairs = [(u.texte, p["text"]) for p in job["cv_passages"]]
        rr[k] = float(max(ce.predict(pairs, batch_size=32)))
    OUT.mkdir(parents=True, exist_ok=True)
    for name, d in [("nli", nli), ("nli+rule", rule), ("cosine", cos), ("rerank", rr)]:
        (OUT / f"{name}.json").write_text(json.dumps(d, indent=0), encoding="utf-8")
    print("encoders done:", len(nli), "units")


PROMPT = """You check a sentence written for a job application against the candidate's CV.

CV passages:
{cv}

Job offer passages:
{offer}

Sentence: {sentence}

Is every fact this sentence states about the candidate (skills, tools, employers, degrees, figures, durations, responsibilities, results, level of expertise, personal qualities) present in the CV passages, possibly paraphrased or translated? Facts about the offer or the company may come from the offer passages. Answer Yes or No."""


def p_yes(model: str, text: str) -> float:
    body = {"model": model, "messages": [{"role": "user", "content": text}], "stream": False, "logprobs": True,
            "top_logprobs": 10, "options": {"temperature": 0, "num_predict": 1, "seed": 42, "num_ctx": 8192}}
    req = urllib.request.Request(OLLAMA, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=600).read())
    tops = r["logprobs"][0]["top_logprobs"]
    y = sum(math.exp(t["logprob"]) for t in tops if t["token"].strip().lower() in ("yes", "oui"))
    n = sum(math.exp(t["logprob"]) for t in tops if t["token"].strip().lower() in ("no", "non"))
    return y / (y + n) if y + n else 0.5


def llm(model: str):
    its = items()
    path = OUT / f"llm_{model.replace(':', '_')}.json"
    done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    OUT.mkdir(parents=True, exist_ok=True)
    todo = [x for x in unit_ids(its) if x[0] not in done]
    for n, (k, u, job, c) in enumerate(todo):
        cv = "\n".join(f"- {p['text']}" for p in job["cv_passages"])
        offer = "\n".join(f"- {p['text']}" for p in job["offer_passages"])
        done[k] = p_yes(model, PROMPT.format(cv=cv, offer=offer, sentence=u.texte))
        if n % 20 == 0:
            path.write_text(json.dumps(done, indent=0), encoding="utf-8")
            print(model, n, "/", len(todo), flush=True)
    path.write_text(json.dumps(done, indent=0), encoding="utf-8")
    print(model, "done:", len(done))


def auc(pos, neg):
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def report():
    its = items()
    gold = {k: c for k, u, job, c in unit_ids(its)}
    scores = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(OUT.glob("*.json"))}
    # combinations: a unit passes only if both scorers pass, as a product-free rank: min of the two ranks
    def rank01(d):
        ks = sorted(d, key=lambda k: d[k])
        return {k: i / (len(ks) - 1) for i, k in enumerate(ks)}
    llms = [n for n in scores if n.startswith("llm_")]
    for m in llms:
        a, b = rank01(scores["nli+rule"]), rank01(scores[m])
        scores[f"min(nli+rule, {m})"] = {k: min(a[k], b[k]) for k in a if k in b}
        scores[f"mean(nli+rule, {m})"] = {k: (a[k] + b[k]) / 2 for k in a if k in b}
    keys = sorted(gold)
    rng = random.Random(2026)
    lines = ["# Verifier benchmark (dev only, A4 dev labels)", "",
             f"Units: {sum(c == 'S' for c in gold.values())} supported (S), {sum(c in 'UC' for c in gold.values())} unsupported (U/C), "
             f"from {len(its)} dev applications. Labels are Claude's (docs/annotation-a4.md). The spent A4 test is not read.", "",
             "AUC = probability that a supported unit scores above an unsupported one. "
             "Recall of U at 90 % / 80 % of S kept = share of unsupported units caught when the threshold keeps 90 % / 80 % of the supported ones "
             "(the threshold is set on these same units, so it is optimistic for every scorer alike).", "",
             "| Verifier | AUC (95 % CI) | U caught, 90 % S kept | U caught, 80 % S kept |", "|---|---|---|---|"]
    rows = []
    for name, d in scores.items():
        ks = [k for k in keys if k in d]
        if len(ks) < len(keys):
            continue
        pos = [d[k] for k in ks if gold[k] == "S"]
        neg = [d[k] for k in ks if gold[k] in "UC"]
        a = auc(pos, neg)
        boots = []
        for _ in range(500):
            s = [rng.choice(ks) for _ in ks]
            p_ = [d[k] for k in s if gold[k] == "S"]
            n_ = [d[k] for k in s if gold[k] in "UC"]
            boots.append(auc(p_, n_))
        boots.sort()
        rec = []
        for keep in (0.9, 0.8):
            t = sorted(pos)[int((1 - keep) * len(pos))]
            rec.append(sum(n < t for n in neg) / len(neg))
        rows.append((a, f"| {name} | {a:.3f} ({boots[12]:.3f}–{boots[487]:.3f}) | {rec[0]:.0%} | {rec[1]:.0%} |"))
    lines += [r for _, r in sorted(rows, key=lambda x: -x[0])]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "encoders":
        encoders()
    elif cmd == "llm":
        llm(sys.argv[2])
    else:
        report()
