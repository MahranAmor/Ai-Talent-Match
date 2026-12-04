"""Dev only: compare verifier settings on Claude's dev labels (AUC, and precision/recall at thresholds).

A unit flagged by the qualifier rule scores -1 (flagged at every threshold); t=0.0 is the rule alone.

  python scripts/a4_nli_dev.py

Nothing is written to the runs; the chosen setting is then frozen in verify.py (docs/annotation-a4.md).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.schema import Application, Passage  # noqa: E402
from candidature.verify import Verifier  # noqa: E402

A4 = DATA / "a4"
SETTINGS = {
    "blocks/prefixed": dict(blocks=True, split=True, offer_mode="prefixed"),
    "blocks/no-offer": dict(blocks=True, split=True, offer_mode="none"),
    "lines/no-offer": dict(blocks=False, split=True, offer_mode="none"),
}


def auc(pos: list[float], neg: list[float]) -> float:
    """P(score of a supported unit > score of an unsupported one)."""
    if not pos or not neg:
        return float("nan")
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def main():
    labels = json.loads((A4 / "labels_dev.json").read_text(encoding="utf-8"))
    jobs = {j["app_id"]: j for j in json.loads((A4 / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    items = []
    for key, lab in labels.items():
        run, app_id = key.split("/")
        app = Application.model_validate_json((A4 / "runs" / "dev" / run / f"{app_id}.json").read_text(encoding="utf-8"))
        items.append((run, app, lab))
    v = Verifier()
    for name, cfg in SETTINGS.items():
        v.blocks, v.split, v.offer_mode = cfg["blocks"], cfg["split"], cfg["offer_mode"]
        scored = []
        for run, app, lab in items:
            j = jobs[app.app_id]
            units = [u.model_copy() for u in app.units]
            v.check(units, [Passage(**p) for p in j["cv_passages"]], [Passage(**p) for p in j["offer_passages"]])
            scored += [(c, u.p_entail if not u.qualifiers else -1.0) for c, u in zip(lab, units) if c in "SUC"]
        pos = [p for c, p in scored if c == "S"]
        neg = [p for c, p in scored if c in "UC"]
        line = [f"{name:13s} AUC {auc(pos, neg):.3f}  n={len(scored)} (U={len(neg)})"]
        for t in (0.0, 0.1, 0.3, 0.5, 0.7, 0.9, 0.97):
            tp = sum(p < t for p in neg)
            fp = sum(p < t for p in pos)
            line.append(f"t={t}: P {tp / max(tp + fp, 1):.2f} R {tp / len(neg):.2f} keep-S {1 - fp / len(pos):.2f}")
        print(" | ".join(line), flush=True)


if __name__ == "__main__":
    main()
