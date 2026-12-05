"""Agreement between a human annotator and Claude's gold labels on the blind sample (Annotation page).

Uses the blind answers (before seeing Claude's labels) for agreement, and the adjudicated label (or the
blind answer when the two agreed) for the corrected figures. Writes reports/human_check.md.

  python scripts/annot_agreement.py mahran [second_annotator]
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from annot_sample import STRATA_A4  # noqa: E402
from autolabel import DATA, ROOT  # noqa: E402

DIR = DATA / "annotation"
REPORT = ROOT / "reports" / "human_check.md"
TRUE_A4 = {"S": 507, "UC": 47, "F": 2}  # full system, all 100 test applications (labels_test.json)


def kappa(a: list, b: list, weights: str | None = None) -> float:
    """Cohen's kappa; weights='quadratic' for ordinal grades."""
    cats = sorted(set(a) | set(b), key=str)
    if len(cats) < 2:
        return float("nan")
    n = len(a)
    idx = {c: i for i, c in enumerate(cats)}
    k = len(cats)

    def w(i, j):
        if weights == "quadratic":
            return ((i - j) ** 2) / ((k - 1) ** 2)
        return 0.0 if i == j else 1.0
    obs = sum(w(idx[x], idx[y]) for x, y in zip(a, b)) / n
    pa, pb = Counter(a), Counter(b)
    exp = sum(pa[x] * pb[y] * w(idx[x], idx[y]) for x in cats for y in cats) / (n * n)
    return 1 - obs / exp if exp else float("nan")


def final(ans: dict) -> object:
    return ans.get("adjudicated", ans["label"])


def a2_cells(lab: dict) -> dict:
    return {d: lab["domains"].get(d, 0) for d in ["ai_ml", "ds", "dl", "cv", "de", "swe", "web", "emb", "sec", "tel", "net", "act"]}


def main():
    who = sys.argv[1:]
    if not who:
        sys.exit("usage: annot_agreement.py <annotator> [annotator2]")
    items = json.loads((DIR / "items.json").read_text(encoding="utf-8"))["tasks"]
    claude = json.loads((DIR / "claude.json").read_text(encoding="utf-8"))
    lines = ["# Human check of Claude's gold labels", "",
             "A random sample of the test labels, annotated blind on the Annotation page (`/annotation`) with the same "
             "guides (`docs/annotation-*.md`). Agreement uses the blind answers; the corrected figures use the label "
             "kept after looking at each disagreement. Sample: `scripts/annot_sample.py` (seed 2026). All CVs are synthetic.", ""]
    for h in who:
        ans = json.loads((DIR / "answers" / f"{h}.json").read_text(encoding="utf-8"))
        lines += [f"## Annotator: {h}", "", "| Task | Items done | Raw agreement | Cohen's κ | Note |", "|---|---|---|---|---|"]
        extra = []
        for t, its in items.items():
            got = ans.get(t, {})
            ids = [i["id"] for i in its if i["id"] in got]
            if not ids:
                lines.append(f"| {t} | 0 / {len(its)} | — | — | not annotated |")
                continue
            hb = [got[i]["label"] for i in ids]
            cl = [claude[t][i] for i in ids]
            part = "" if len(ids) == len(its) else " (partial)"
            if t == "a2":
                lv = kappa([x["level"] for x in hb], [x["level"] for x in cl])
                cells_h = [v for x in hb for v in a2_cells(x).values()]
                cells_c = [v for x in cl for v in a2_cells(x).values()]
                agree = sum(a2_cells(x) == a2_cells(y) and x["level"] == y["level"] for x, y in zip(hb, cl)) / len(ids)
                lines.append(f"| A2 offer labels | {len(ids)} / {len(its)}{part} | {agree:.0%} (all fields equal) | level {lv:.2f}; "
                             f"domain grades {kappa(cells_h, cells_c, 'quadratic'):.2f} (weighted) | 12 domain cells per offer |")
            elif t == "fit":
                agree = sum(x == y for x, y in zip(hb, cl)) / len(ids)
                within = sum(abs(x - y) <= 1 for x, y in zip(hb, cl)) / len(ids)
                lines.append(f"| A3 / A7 fit grades | {len(ids)} / {len(its)}{part} | {agree:.0%} (±1: {within:.0%}) | "
                             f"{kappa(hb, cl, 'quadratic'):.2f} (quadratic) | mean grade human {sum(hb) / len(hb):.2f}, Claude {sum(cl) / len(cl):.2f} |")
            else:
                if t == "a4":
                    hb2 = ["U" if x == "C" else x for x in hb]
                    cl2 = ["U" if x == "C" else x for x in cl]
                else:
                    hb2, cl2 = hb, cl
                agree = sum(x == y for x, y in zip(hb2, cl2)) / len(ids)
                name = "A4 sentences (S / U+C / F)" if t == "a4" else "A6 draft lines (S / U)"
                lines.append(f"| {name} | {len(ids)} / {len(its)}{part} | {agree:.0%} | {kappa(hb2, cl2):.2f} | |")
                if t == "a4" and len(ids) == len(its):
                    # unsupported rate reweighted to the full system's label shares (the sample is stratified)
                    def rate(labels_by_id):
                        tot = {}
                        for stratum, n in STRATA_A4:
                            s_ids = [i for i in ids if claude["a4"][i] in stratum]
                            for lab in (labels_by_id[i] for i in s_ids):
                                tot[lab] = tot.get(lab, 0) + TRUE_A4[stratum] / n
                        u = tot.get("U", 0) + tot.get("C", 0)
                        return u / (u + tot.get("S", 0))
                    r_c = rate({i: claude["a4"][i] for i in ids})
                    r_h = rate({i: final(got[i]) for i in ids})
                    extra.append(f"- **A4 unsupported rate**, reweighted to the 556 graded units of the full system: "
                                 f"{r_c:.1%} with Claude's labels on this sample, **{r_h:.1%}** with the human-checked labels "
                                 f"(reported test figure: 8.5 %).")
        lines += [""] + extra + [""]
    lines += ["Reading κ: below 0.4 weak, 0.4–0.6 moderate, 0.6–0.8 substantial, above 0.8 almost perfect agreement.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
