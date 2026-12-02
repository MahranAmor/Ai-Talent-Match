"""Evaluate stage 4 (ESCO linking) and calibrate the "not in ESCO" threshold.

Data: TechWolf skill-extraction tech + house test sets (English job ads; mentions linked to ESCO,
"LABEL NOT PRESENT" = not in ESCO, "UNDERSPECIFIED" left out). Sentences are split in two halves
by a hash: the threshold is chosen on the calibration half and measured on the other half only.
Gold labels are ESCO preferred names; names missing from this ESCO version are dropped (counted).
The threshold is saved to data/models/esco_link.json; the report to reports/stage4.md.
Real dev CVs (no ESCO answers) are linked for a check by eye.
"""
import csv
import hashlib
import json
import time
from collections import defaultdict
from pathlib import Path

from autolabel import DATA, real_files
from profileur.entities import EntityType, SkillDictionary, _key, extract_entities
from profileur.extract import extract
from profileur.language import guess_language
from profileur.link_esco import DEFAULT_MODEL, EscoLinker
from profileur.segment import CrfSegmenter

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "stage4.md"
CONFIG = DATA / "models" / "esco_link.json"


def load_queries(linker):
    """(mention, sentence, gold concept indices or None for "not in ESCO", half) per unique mention."""
    rows = [r for f in ("tech", "house") for r in csv.DictReader((DATA / "esco" / "eval" / f"techwolf_{f}.csv").open(encoding="utf-8"))]
    groups, missing = defaultdict(set), 0
    nil = set()
    for r in rows:
        span = (r["span"] or "").strip()
        if not span or r["label"] == "UNDERSPECIFIED":
            continue
        key = (span, r["sentence"])
        if r["label"] == "LABEL NOT PRESENT":
            nil.add(key)
            continue
        j = linker.exact.get(_key(r["label"]))
        if j is None:
            missing += 1
            continue
        groups[key].add(j)
    queries = []
    for key in sorted(set(groups) | nil):
        gold = sorted(groups[key]) if key in groups else None
        half = int(hashlib.sha1(key[1].encode("utf-8")).hexdigest(), 16) % 2
        queries.append((key[0], key[1], gold, "calibration" if half == 0 else "evaluation"))
    return queries, missing


def ranking(linker, mentions):
    """Concept ranking per mention (exact match first, then dense) and the top-1 score."""
    dense = linker.candidates(mentions, k=50)
    out = []
    for m, cands in zip(mentions, dense):
        exact = linker.exact_match(m)
        order = ([exact] if exact is not None else []) + [j for j, _ in cands if j != exact]
        out.append((order, 1.0 if exact is not None else cands[0][1], exact is not None))
    return out


def metrics(items, threshold):
    """items: (gold, order, score, exact). Ranking metrics on linked mentions; NIL and end-to-end with the threshold."""
    linked = [(g, o) for g, o, s, e in items if g]
    acc = {k: sum(bool(set(o[:k]) & set(g)) for g, o in linked) / len(linked) for k in (1, 5, 50)}
    mrr = sum(next((1 / (i + 1) for i, j in enumerate(o) if j in g), 0.0) for g, o in linked) / len(linked)
    tp = fp = fn = correct = 0
    for g, o, s, e in items:
        predicted_nil = s < threshold
        if g is None:
            tp, fn = tp + predicted_nil, fn + (not predicted_nil)
            correct += predicted_nil
        else:
            fp += predicted_nil
            correct += (not predicted_nil) and o[0] in g
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"n": len(items), "linked": len(linked), "acc@1": acc[1], "acc@5": acc[5], "recall@50": acc[50], "mrr": mrr,
            "nil_p": p, "nil_r": r, "nil_f1": 2 * p * r / (p + r) if p + r else 0.0, "end_to_end": correct / len(items)}


def cv_set(linker, threshold):
    """The 150 hand-decided mentions from real dev CVs (scripts/build_link_set.py, docs/annotation-stage4.md)."""
    pool = json.loads((DATA / "esco" / "eval" / "cv_link_pool.json").read_text(encoding="utf-8"))
    gold = json.loads((DATA / "esco" / "eval" / "cv_link_gold.json").read_text(encoding="utf-8"))
    index = {uri.rsplit("/", 1)[-1]: j for j, (uri, _) in enumerate(linker.concepts)}
    items, noise, rows = [], [], []
    for m, (order, score, exact) in zip(pool, ranking(linker, [m["mention"] for m in pool])):
        g = gold[m["id"]]
        if g["answer"] == "not_skill":
            noise.append(score < threshold)
            continue
        concepts = [index[c] for c in g.get("concepts", [])]  # KeyError = a wrong id in the answers
        items.append((concepts or None, order, score, exact))
        rows.append((m, g, order, score, concepts))
    return items, noise, rows


def cv_lines(linker, threshold):
    items, noise, rows = cv_set(linker, threshold)
    m, best = metrics(items, threshold), None
    grid = [round(0.70 + 0.005 * i, 3) for i in range(61)]
    best = max(grid, key=lambda t: (metrics(items, t)["end_to_end"], -t))
    mb = metrics(items, best)
    n_nil = sum(g is None for g, *_ in items)
    lines = ["## CV set: 150 mentions from the real dev CVs", "",
             "Answers decided by Claude from the CV line and ESCO (docs/annotation-stage4.md); the user did not",
             "label. These CVs were also used to fix stage 4, so these are development figures.", "",
             f"{len(items)} skills ({len(items) - n_nil} in ESCO, {n_nil} not in ESCO) and {len(noise)} extraction "
             f"errors (not a skill), left out of the scores.", "",
             f"| Metric | Threshold {threshold} (from TechWolf) | Target |", "|---|---|---|",
             f"| acc@1 | {m['acc@1']:.3f} | >= 0.70 |", f"| acc@5 | {m['acc@5']:.3f} | >= 0.90 |",
             f"| recall@50 | {m['recall@50']:.3f} | >= 0.90 |",
             f"| Not in ESCO: precision / recall | {m['nil_p']:.3f} / {m['nil_r']:.3f} | - |",
             f"| Not in ESCO: F1 | {m['nil_f1']:.3f} | >= 0.70 |",
             f"| End-to-end accuracy | {m['end_to_end']:.3f} | - |", "",
             f"For information only (not used): the best threshold on this set would be {best} "
             f"(end-to-end {mb['end_to_end']:.3f}, not-in-ESCO F1 {mb['nil_f1']:.3f}).",
             f"Extraction errors marked \"not in ESCO\" at {threshold}: {sum(noise)}/{len(noise)} "
             "(they would at least not add a wrong ESCO skill).", "", "Errors:", ""]
    for mention, g, order, score, concepts in rows:
        predicted = None if score < threshold else order[0]
        ok = predicted in concepts if concepts else predicted is None
        if not ok:
            got = linker.concepts[predicted][1] if predicted is not None else "not in ESCO"
            want = " / ".join(linker.concepts[c][1] for c in concepts) if concepts else "not in ESCO"
            lines.append(f"- `{mention['mention']}` ({mention['lang']}): got {got} ({score:.3f}), expected {want}")
    return lines + [""]


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL, help="encoder (a fine-tuned one: data/models/e5_esco)")
    ap.add_argument("--save", action="store_true", help="write the model and threshold to esco_link.json")
    args = ap.parse_args()
    t0 = time.time()
    model_name = args.model
    linker = EscoLinker(DATA / "esco" / "esco_skills.jsonl", DATA / "models", model_name)
    queries, missing = load_queries(linker)
    ranked = ranking(linker, [q[0] for q in queries])
    items = {"calibration": [], "evaluation": []}
    exact_stats = defaultdict(int)
    for (m, s, gold, half), (order, score, exact) in zip(queries, ranked):
        items[half].append((gold, order, score, exact))
        if exact:
            exact_stats["n"] += 1
            exact_stats["right"] += bool(gold) and order[0] in gold
            exact_stats["nil"] += gold is None
    # Threshold: best end-to-end accuracy on the calibration half
    grid = [round(0.70 + 0.005 * i, 3) for i in range(61)]
    best = max(grid, key=lambda t: (metrics(items["calibration"], t)["end_to_end"], -t))
    config = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    if args.save or not CONFIG.exists():  # other keys (occupations, reranker) are kept
        config.update({"model": model_name, "nil_threshold": best,
                       "chosen_on": "TechWolf calibration half, best end-to-end accuracy"})
        CONFIG.write_text(json.dumps(config, indent=1), encoding="utf-8")
    cal, ev = metrics(items["calibration"], best), metrics(items["evaluation"], best)
    no_nil = metrics(items["evaluation"], -1.0)

    lines = ["# Stage 4: ESCO linking", "",
             f"Model: `{model_name}` (dense retrieval over {len(linker.forms)} ESCO labels of {len(linker.concepts)} concepts),",
             "after an exact match on ESCO labels. Data: TechWolf tech + house test sets (English job ads), split by",
             f"sentence into a calibration half and an evaluation half. {missing} gold rows name a concept missing from this",
             "ESCO version and are dropped.", "",
             f"\"Not in ESCO\" threshold chosen on the calibration half: **{best}** (cosine similarity of the best label).", "",
             "| Metric | Calibration half | **Evaluation half** | Target (spec 6.6) |", "|---|---|---|---|"]
    rows = [("Mentions (with an ESCO answer)", lambda m: f"{m['n']} ({m['linked']})", "-"),
            ("acc@1", lambda m: f"{m['acc@1']:.3f}", ">= 0.70"), ("acc@5", lambda m: f"{m['acc@5']:.3f}", ">= 0.90"),
            ("recall@50", lambda m: f"{m['recall@50']:.3f}", ">= 0.90"), ("MRR", lambda m: f"{m['mrr']:.3f}", "-"),
            ("Not in ESCO: precision / recall", lambda m: f"{m['nil_p']:.3f} / {m['nil_r']:.3f}", "-"),
            ("Not in ESCO: F1", lambda m: f"{m['nil_f1']:.3f}", ">= 0.70"),
            ("End-to-end accuracy (right concept, or rightly not in ESCO)", lambda m: f"{m['end_to_end']:.3f}", "-")]
    lines += [f"| {name} | {f(cal)} | **{f(ev)}** | {target} |" for name, f, target in rows]
    lines += ["", f"Without the threshold (every mention forced onto a concept), end-to-end accuracy on the evaluation "
                  f"half is {no_nil['end_to_end']:.3f}: the \"not in ESCO\" option adds {ev['end_to_end'] - no_nil['end_to_end']:+.3f}.", "",
              f"Exact matches: {exact_stats['n']} mentions, {exact_stats['right']} right, {exact_stats['nil']} marked "
              "\"not in ESCO\" by the annotators (an ESCO label exists, but they judged it not meant).", ""]

    lines += cv_lines(linker, best)
    linker.threshold = best
    crf = CrfSegmenter.load(DATA / "models" / "stage2_crf.pkl")
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    lines += ["## Real dev CVs (no ESCO answers: check by eye; levels 1-2 skills, first 12 per CV)", ""]
    for pdf in real_files("dev"):
        doc = extract(pdf)
        ents = extract_entities(doc, crf.predict(doc), skills)
        mentions = list(dict.fromkeys(e.text.replace("\n", " ") for e in ents.entities if e.type is EntityType.SKILL))[:12]
        lang = guess_language(doc.text)
        lines.append(f"- **{pdf.name}** (language: {lang})")
        for r in linker.link(mentions):
            target = f"{r.esco_label} ({r.method}, {r.score:.3f})" if r.esco_uri else f"not in ESCO ({r.score:.3f})"
            lines.append(f"  - {r.mention} -> {target}")
    lines += ["", f"Evaluated in {time.time() - t0:.0f}s.", ""]
    report = REPORT if model_name == DEFAULT_MODEL else REPORT.with_name(f"stage4_{Path(model_name).name}.md")
    report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
