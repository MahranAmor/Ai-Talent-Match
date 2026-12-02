"""Train and compare the stage 2 segmenters on development data.

Train: original template (T00) train profiles + varied templates T01-T04 (weighted x5, so the
       24 varied CVs count as much as the 120 original ones).
Dev:   T00 dev profiles, T05, T06 (two styles never seen in training).
The heading dictionary is learned from the training CVs' section titles only.
Model settings are chosen on the mean boundary F1 over the three dev groups. Test profiles
and templates (T07, T08) are not opened. The chosen CRF is saved to data/models/stage2_crf.pkl.
"""
import time
from collections import defaultdict
from pathlib import Path

from autolabel import labelled, real_labelled
from profileur.segment import (EMPTY_DICTIONARY, CrfSegmenter, HeadingDictionary, Label, LineClassifier,
                               RuleSegmenter, SectionNamer, score)

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "data" / "models" / "stage2_crf.pkl"
REPORT = ROOT / "reports" / "stage2.md"
VARIED_WEIGHT = 5


REAL = "real dev"


def dev_score(model, dev: dict) -> tuple[float, dict]:
    """Mean of line accuracy and boundary F1 over all dev groups, real dev included, plus every group's scores.

    Synthetic dev alone no longer separates the models (most reach 1.000), so settings are chosen
    on all dev groups. This makes every dev score optimistic, real dev included: only the closed
    test sets give fair final numbers.
    """
    results = {g: score([lab for _, lab in items], [model.predict(d) for d, _ in items]) for g, items in dev.items()}
    # Both matter: boundaries say where sections start, accuracy also checks that they get the right name
    return sum((r["accuracy"] + r["boundary_f1"]) / 2 for r in results.values()) / len(results), results


def tune_crf(dictionary, train_docs, train_labels, weights, dev, fit_args=None, **options):
    best = None
    for c1 in (0.01, 0.1, 0.5):
        for c2 in (0.01, 0.1, 0.5):
            m = CrfSegmenter(dictionary, c1=c1, c2=c2, **options).fit(train_docs, train_labels, weights, **(fit_args or {}))
            mean, res = dev_score(m, dev)
            print(f"  {m.name} c1={c1} c2={c2}: mean accuracy/boundary score {mean:.4f} (real dev {res.get(REAL, {}).get('boundary_f1', '-')})")
            if best is None or mean > best[0]:
                best = (mean, res, f"c1={c1}, c2={c2}", m)
    return best


def main() -> None:
    t0 = time.time()
    train_docs, train_labels, weights, train_headings, groups, doc_headings = [], [], [], [], [], []
    for source, w in (("synthetic", 1), ("varied", VARIED_WEIGHT)):
        for group, doc, labels, headings in labelled(source, ["train"]):
            train_docs.append(doc), train_labels.append(labels), weights.append(w)
            groups.append(group), doc_headings.append(headings)
            train_headings += headings
    crossfit = {"groups": groups, "headings": doc_headings}
    dictionary = HeadingDictionary(train_headings)
    dev = defaultdict(list)
    for source in ("synthetic", "varied"):
        for group, doc, labels, _ in labelled(source, ["dev"]):
            dev[group].append((doc, labels))
    dev = dict(sorted(dev.items()))
    for group, doc, labels, _ in real_labelled():
        dev.setdefault(group, []).append((doc, labels))
    print(f"train {len(train_docs)} CVs, dev {sum(map(len, dev.values()))} CVs, "
          f"dictionary of {len(dictionary.words)} heading words, prepared in {time.time() - t0:.0f}s")

    rows = []
    namer = SectionNamer().fit(train_docs, train_labels)
    for label, rules in (
        ("Rules v1: dictionary + heading look", RuleSegmenter(dictionary)),
        ("Rules v2: + one heading style per CV", RuleSegmenter(dictionary, consistent=True)),
        ("Rules v3: + unknown titles named by content", RuleSegmenter(dictionary, consistent=True, namer=namer)),
    ):
        mean, res = dev_score(rules, dev)
        rows.append((label, "-", mean, res))

    best = None
    for c in (0.1, 1.0, 10.0):
        m = LineClassifier(dictionary, c=c).fit(train_docs, train_labels, weights)
        mean, res = dev_score(m, dev)
        print(f"  logistic regression C={c}: mean accuracy/boundary score {mean:.4f}")
        if best is None or mean > best[0]:
            best = (mean, res, f"C={c}")
    rows.append(("Logistic regression", best[2], best[0], best[1]))

    layout_only = tune_crf(EMPTY_DICTIONARY, train_docs, train_labels, weights, dev)
    rows.append(("CRF, layout clues only (no dictionary)", layout_only[2], layout_only[0], layout_only[1]))
    best = None
    for label, options, fit_args in (
        ("CRF", {}, None),
        ("CRF + style and title-above clues", {"style": True}, None),
        ("CRF + style and title-above clues, robust (no exact measurements)", {"style": True, "robust": True}, None),
        ("CRF + style, title-above and content clues, robust", {"style": True, "content": True, "robust": True}, None),
        ("CRF + style, title-above and content clues, robust, unknown titles in training (cross-fitted)",
         {"style": True, "content": True, "robust": True}, crossfit),
    ):
        result = tune_crf(dictionary, train_docs, train_labels, weights, dev, fit_args, **options)
        rows.append((label, result[2], result[0], result[1]))
        if best is None or result[0] > best[0]:
            best = result
    crf = best[3]
    crf.save(MODEL)
    print(f"saved {crf.name} ({best[2]})")

    groups = list(dev)
    head = "| Model | Settings (chosen on dev) | " + " | ".join(f"{g}: accuracy / boundary F1" for g in groups) + " | Selection score: mean of accuracy and boundary F1 (all dev) |"
    table = [head, "|" + "---|" * (3 + len(groups))]
    for name, settings, mean, res in rows:
        cells = " | ".join(f"{res[g]['accuracy']:.3f} / {res[g]['boundary_f1']:.3f}" for g in groups)
        table.append(f"| {name} | {settings} | {cells} | {mean:.3f} |")

    fmt = lambda v: "–" if v is None else f"{v:.3f}"
    label_rows = ["| Label | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    for lab in Label:
        label_rows.append(f"| {lab.value} | " + " | ".join(fmt(best[1][g]["f1_per_label"][lab.value]) for g in groups) + " |")

    state = crf.model.state_features_
    top = sorted(((w, f) for (f, lab), w in state.items() if lab == Label.SECTION_HEADER.value), reverse=True)[:12]
    trans = sorted(crf.model.transition_features_.items(), key=lambda kv: -kv[1])[:8]
    words = ", ".join(f"{w} ({lab.value})" for w, lab in sorted(dictionary.words.items()))

    n_lines = sum(len(lab) for lab in train_labels)
    report = [
        "# Stage 2: section segmentation", "",
        f"Train: {len(train_docs)} CVs ({n_lines} lines): T00 train profiles + T01-T04 (weighted x{VARIED_WEIGHT}).",
        f"Dev: {', '.join(f'{g} ({len(v)} CVs)' for g, v in dev.items())}. T05 and T06 are styles never seen in training.",
        "The heading dictionary is learned from the training CVs' section titles only.",
        "Real dev: 6 friends' CVs (5 people), labels in data/incoming/labels/headings.json.",
        "Settings and the saved CRF variant are chosen on the mean of line accuracy and boundary F1 over all dev groups,",
        "real dev included, because synthetic dev alone no longer separates the models. Every dev score is therefore optimistic;",
        "the closed test sets (T00 test profiles, templates T07-T08, future real CVs) give the final numbers.", "",
        f"Saved CRF variant: **{crf.name}** ({best[2]}).", "",
        "Targets (spec 9.1): line accuracy >= 0.92, boundary F1 >= 0.85.", "",
        *table, "", "## CRF: F1 per label on dev", "", "(– = the label does not occur in that group)", "", *label_rows, "",
        "## CRF: strongest clues for SECTION_HEADER", "",
        *[f"- `{f}`: {w:+.2f}" for w, f in top], "",
        "## CRF: most likely label transitions", "",
        *[f"- {a} -> {b}: {w:+.2f}" for (a, b), w in trans], "",
        f"## Heading dictionary learned from training titles ({len(dictionary.words)} words)", "", words, "",
        f"Model saved to `{MODEL.relative_to(ROOT).as_posix()}`. Total time {time.time() - t0:.0f}s.", "",
    ]
    REPORT.write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
