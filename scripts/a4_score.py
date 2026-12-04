"""Unsupported rate from Claude's labels, and the NLI verifier's precision/recall against them.

  python scripts/a4_score.py --set dev [--thresholds 0.3 0.5 0.7]

Labels: data/a4/labels_<set>.json, {"<run>/<app_id>": "SUF-..."} aligned with the units (docs/annotation-a4.md).
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.schema import Application  # noqa: E402

A4 = DATA / "a4"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def pairs(set_: str):
    """(run, label, unit) for every graded, kept unit."""
    labels = json.loads((A4 / f"labels_{set_}.json").read_text(encoding="utf-8"))
    for key, lab in labels.items():
        run, app_id = key.split("/")
        app = Application.model_validate_json((A4 / "runs" / set_ / run / f"{app_id}.json").read_text(encoding="utf-8"))
        if len(lab) != len(app.units):
            raise ValueError(f"{key}: {len(lab)} labels for {len(app.units)} units")
        for c, u in zip(lab, app.units):
            if c != "-" and not u.removed:
                yield run, ("U" if c == "C" else c), u


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="dev")
    ap.add_argument("--thresholds", nargs="+", type=float, default=[0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8])
    a = ap.parse_args()
    rows = list(pairs(a.set))
    by = defaultdict(list)
    for run, lab, u in rows:
        by[run].append((lab, u))
    print("| run | apps-units | S | U | F | unsupported U/(S+U) | 95 % CI | U/all | NLI flag rate |")
    print("|---|---|---|---|---|---|---|---|---|")
    for run, xs in sorted(by.items()):
        n = defaultdict(int)
        for lab, _ in xs:
            n[lab] += 1
        su = n["S"] + n["U"]
        lo, hi = wilson(n["U"], su)
        flag = sum(u.supported is False for _, u in xs) / len(xs)
        print(f"| {run} | {len(xs)} | {n['S']} | {n['U']} | {n['F']} | {n['U'] / max(su, 1) * 100:.1f} % "
              f"| {lo * 100:.1f}–{hi * 100:.1f} % | {n['U'] / len(xs) * 100:.1f} % | {flag * 100:.1f} % |")
    graded = [(lab, u) for _, lab, u in rows if lab in "SU" and u.p_entail is not None]
    print(f"\nNLI flag vs labels (flag = p_entail < t; positive = U), {len(graded)} S/U units")
    print("| threshold | precision | recall | F1 | flagged |")
    print("|---|---|---|---|---|")
    for t in a.thresholds:
        tp = sum(lab == "U" and u.p_entail < t for lab, u in graded)
        fp = sum(lab == "S" and u.p_entail < t for lab, u in graded)
        fn = sum(lab == "U" and u.p_entail >= t for lab, u in graded)
        p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
        print(f"| {t} | {p:.2f} | {r:.2f} | {2 * p * r / max(p + r, 1e-9):.2f} | {tp + fp} |")


if __name__ == "__main__":
    main()
