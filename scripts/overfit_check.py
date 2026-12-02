"""Overfitting checks for stage 3 level 3 (the fine-tuned NER model).

1. Learning curve: training loss against dev loss, per epoch.
2. Train vs dev gap: the same metrics on training CVs and on dev CVs.
3. Seen vs unseen: dev recall on entities whose text appears in training, and on entities whose
   text never does. A model that memorised names collapses on the unseen ones.
4. Seed stability: dev F1 of every model trained with a different seed.
5. Synthetic -> real: the same model on the real dev CVs, against hand-written answers
   (data/incoming/labels/entities.json).
Writes reports/overfitting.md. Test sets stay closed.
"""
import ast
import bisect
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

from autolabel import DATA, ROOT, load, real_labelled
from ner_data import examples
from profileur.entities import _key
from profileur.ner import ALLOWED_SECTIONS, TYPES, NerModel, section_filter
from profileur.segment import CrfSegmenter

REPORT = ROOT / "reports" / "overfitting.md"
REAL_GOLD = DATA / "incoming" / "labels" / "entities.json"
DETAILED = ("ner_mdeberta", "ner_mdeberta_aug")  # models that get the slower checks
MODELS = sorted(p for p in (DATA / "models").glob("ner_mdeberta*") if (p / "config.json").exists())


def prf(tp, n_pred, n_gold):
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def overlaps(x, ys):
    return any(x[0] < y[1] and y[0] < x[1] and x[2] == y[2] for y in ys)


def score(pairs) -> dict:
    """pairs: (gold spans, predicted spans) per CV -> strict and partial P/R/F1 per type."""
    out = {}
    for typ in TYPES:
        n_g = n_p = strict = part_p = part_g = 0
        for gold, pred in pairs:
            g = [s for s in gold if s[2] == typ]
            p = [s for s in pred if s[2] == typ]
            n_g, n_p = n_g + len(g), n_p + len(p)
            strict += len(set(g) & set(p))
            part_p += sum(overlaps(x, g) for x in p)
            part_g += sum(overlaps(x, p) for x in g)
        sp = prf(strict, n_p, n_g)
        pp = (part_p / n_p if n_p else 0.0, part_g / n_g if n_g else 0.0)
        pf = 2 * pp[0] * pp[1] / (pp[0] + pp[1]) if sum(pp) else 0.0
        out[typ] = {"gold": n_g, "strict": sp, "partial_f1": pf}
    return out


def in_scope(spans, doc, labels):
    """Keep spans whose line lies in a section where their type belongs."""
    starts = [l.start for l in doc.lines]
    return [s for s in spans if s[2] not in ALLOWED_SECTIONS
            or labels[max(0, bisect.bisect_right(starts, s[0]) - 1)] in ALLOWED_SECTIONS[s[2]]]


def learning_curve(model_dir: Path) -> list[tuple]:
    path = model_dir / "learning_curve.json"
    if path.exists():
        history = json.loads(path.read_text(encoding="utf-8"))
    else:  # the first run predates learning_curve.json: read its log
        log = (DATA / "models" / "train_ner.log").read_text(encoding="utf-8", errors="ignore").replace("\r", "\n")
        history = [ast.literal_eval(m) for m in re.findall(r"\{'(?:loss|eval_loss)'[^{}]*\}", log)]
    rows, last_train = [], None
    for e in history:
        if "loss" in e:
            last_train = e["loss"]
        if "eval_loss" in e:
            rows.append((round(e["epoch"]), last_train, e["eval_loss"]))
    return rows


def real_gold():
    """(doc, gold spans, gold labels) for each real dev CV; stops on a gold string not in its section."""
    answers = load(REAL_GOLD)["cvs"]
    for _, doc, labels, _ in real_labelled():
        spans = []
        for typ, strings in answers[doc.source_name].items():
            for s in strings:
                hits = [m.start() for m in re.finditer(re.escape(s), doc.text)
                        if (m.start() == 0 or not doc.text[m.start() - 1].isalnum())
                        and (m.end() == len(doc.text) or not doc.text[m.end()].isalnum())]
                hits = in_scope([(h, h + len(s), typ) for h in hits], doc, labels)
                if not hits:
                    raise ValueError(f"{doc.source_name}: gold {typ} {s!r} not found in its sections")
                spans += hits
        yield doc, sorted(set(spans)), labels


def main() -> None:
    crf = CrfSegmenter.load(DATA / "models" / "stage2_crf.pkl")
    train = {}
    for source in ("synthetic", "varied"):
        for _, doc, spans in examples(source, ["train"]):
            train[doc.source_sha256] = (doc, spans)
    dev = [(g if s == "varied" else "T00 dev", doc, spans) for s in ("synthetic", "varied")
           for g, doc, spans in examples(s, ["dev"])]
    seen = defaultdict(set)
    for doc, spans in train.values():
        for a, b, t in spans:
            seen[t].add(_key(doc.text[a:b]))
    reals = list(real_gold())

    results = {}
    for model_dir in MODELS:
        ner = NerModel(model_dir)
        r = {"curve": learning_curve(model_dir)}

        def predict(doc, labels):
            return [(e.start, e.end, e.type.value) for e in section_filter(ner.predict(doc), doc, labels)]

        dev_pairs = []
        for _, doc, spans in dev:
            labels = crf.predict(doc)
            dev_pairs.append((in_scope(spans, doc, labels), predict(doc, labels), doc))
        r["dev"] = score([(g, p) for g, p, _ in dev_pairs])
        real_pairs = [(gold, in_scope(predict(doc, crf.predict(doc)), doc, labels)) for doc, gold, labels in reals]
        r["real"] = score(real_pairs)
        if model_dir.name in DETAILED:  # the slower checks
            train_pairs = []
            for doc, spans in train.values():
                labels = crf.predict(doc)
                train_pairs.append((in_scope(spans, doc, labels), predict(doc, labels)))
            r["train"] = score(train_pairs)
            novelty = defaultdict(lambda: [0, 0, 0, 0])  # seen gold, seen found, unseen gold, unseen found
            for gold, pred, doc in dev_pairs:
                for a, b, t in gold:
                    found = overlaps((a, b, t), pred)
                    k = 0 if _key(doc.text[a:b]) in seen[t] else 2
                    novelty[t][k] += 1
                    novelty[t][k + 1] += found
            r["novelty"] = novelty
            r["real_detail"] = [(doc.source_name, sorted(set(gold) - set(p)), sorted(set(p) - set(gold)), doc)
                                for (doc, gold, _), (_, p) in zip(reals, real_pairs)]
        results[model_dir.name] = r
        print("done", model_dir.name)

    main_r = results["ner_mdeberta"]
    lines = ["# Overfitting checks: stage 3 level 3 (fine-tuned mDeBERTa-v3)", "",
             "Dev = T00 dev profiles + templates T05, T06 (styles never seen in training). Real dev = 6 friends' CVs",
             "with hand-written answers. Section rule applied, answers and predictions in the same sections. Test sets closed.", "",
             "## 1. Learning curve (deployed model, seed 42)", "", "| Epoch | Training loss | Dev loss |", "|---|---|---|"]
    lines += [f"| {e} | {t:.4f} | {d:.4f} |" for e, t, d in main_r["curve"]]
    best = min(main_r["curve"], key=lambda x: x[2])
    lines += ["", f"Dev loss is lowest at epoch {best[0]}; the saved model is that epoch's (load_best_model_at_end).", "",
              "## 2. Train vs dev vs real: strict F1 (partial F1 in brackets)", "",
              "| Type | Train | Dev (synthetic) | Real dev | Gold spans: dev / real |", "|---|---|---|---|---|"]
    for typ in TYPES:
        t, d, rl = main_r["train"][typ], main_r["dev"][typ], main_r["real"][typ]
        lines.append(f"| {typ} | {t['strict'][2]:.3f} ({t['partial_f1']:.3f}) | {d['strict'][2]:.3f} ({d['partial_f1']:.3f}) | "
                     f"{rl['strict'][2]:.3f} ({rl['partial_f1']:.3f}) | {d['gold']} / {rl['gold']} |")
    lines += ["", "Real dev has no SKILL answers yet (dozens per CV), so its SKILL column is empty.", "",
              "## 3. Seen vs unseen entities (dev recall, partial match)", "",
              "Seen = the entity's text also appears as that type in a training CV.", "",
              "| Type | Seen: recall | Unseen: recall | Unseen share of dev entities |", "|---|---|---|---|"]
    for typ in TYPES:
        sg, sf, ug, uf = main_r["novelty"][typ]
        lines.append(f"| {typ} | {sf / max(sg, 1):.3f} ({sg}) | {uf / max(ug, 1):.3f} ({ug}) | {ug / max(sg + ug, 1):.1%} |")
    lines += ["", "## 4. Seed stability: strict F1 on synthetic dev / real dev", "",
              "| Type | " + " | ".join(results) + " | Mean ± std (real dev) |", "|---|" + "---|" * (len(results) + 1)]
    for typ in TYPES:
        cells = [f"{r['dev'][typ]['strict'][2]:.3f} / {r['real'][typ]['strict'][2]:.3f}" for r in results.values()]
        reals_f = [r["real"][typ]["strict"][2] for r in results.values()]
        sd = statistics.stdev(reals_f) if len(reals_f) > 1 else 0.0
        lines.append(f"| {typ} | " + " | ".join(cells) + f" | {statistics.mean(reals_f):.3f} ± {sd:.3f} |")
    groups = {"without augmentation": [r for n, r in results.items() if "aug" not in n],
              "with augmentation": [r for n, r in results.items() if "aug" in n]}
    if all(len(g) > 1 for g in groups.values()):
        def ms(values):
            return f"{statistics.mean(values):.3f} ± {statistics.stdev(values):.3f}"
        lines += ["", "## 7. Augmentation over seeds: strict F1, mean ± std", "",
                  f"Seeds per group: {', '.join(f'{k} {len(v)}' for k, v in groups.items())}.", "",
                  "| Type | Synthetic dev: without | Synthetic dev: with | Real dev: without | Real dev: with |",
                  "|---|---|---|---|---|"]
        for typ in TYPES:
            cells = [ms([r[split][typ]["strict"][2] for r in groups[g]])
                     for split in ("dev", "real") for g in ("without augmentation", "with augmentation")]
            lines.append(f"| {typ} | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} |")
    if "ner_mdeberta_aug" in results:
        aug = results["ner_mdeberta_aug"]
        lines += ["", "## 6. Format augmentation: before -> after (seed 42)", "",
                  "Training CVs rewritten in real-CV entry formats (scripts/ner_augment.py); dev and real dev unchanged.",
                  "Cells: strict F1 (partial F1).", "",
                  "| Type | Train | Synthetic dev | Real dev | Unseen recall (dev) |", "|---|---|---|---|---|"]
        for typ in TYPES:
            def cell(key):
                b, a = main_r[key][typ], aug[key][typ]
                return f"{b['strict'][2]:.3f} -> {a['strict'][2]:.3f} ({b['partial_f1']:.3f} -> {a['partial_f1']:.3f})"
            ub, ua = main_r["novelty"][typ], aug["novelty"][typ]
            lines.append(f"| {typ} | {cell('train')} | {cell('dev')} | {cell('real')} | "
                         f"{ub[3] / max(ub[2], 1):.3f} -> {ua[3] / max(ua[2], 1):.3f} |")
        main_r = aug
        lines += ["", "Section 5 below lists the augmented model's remaining real dev mistakes."]
    lines += ["", "## 5. Real dev: what the model misses and adds", ""]
    for name, missed, extra, doc in main_r["real_detail"]:
        show = lambda spans: "; ".join(f"{t}: {doc.text[a:b]!r}" for a, b, t in spans if t != "SKILL") or "-"
        lines += [f"- **{name}**", f"  - missed: {show(missed)}", f"  - extra: {show(extra)}"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
