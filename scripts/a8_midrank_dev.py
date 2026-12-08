"""Adam's review, point 4: does the counterfactual audit show a gap below the top of the ranking?

DEV only (splits/a8.json "dev" CVs on the 4 A7 dev offers; the A8 test is spent). Uses the app's code
path (engine.perturbed_profiles, engine.score), so the congé-parental fix is included. Each audited CV
is ranked among the 60 applicants (its stored profile replaced by the fresh control); the score gap and
rank change of every variant are grouped by the control's rank band.

  python scripts/a8_midrank_dev.py            # writes data/a8/midrank_dev.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from service import engine  # noqa: E402

VARIANTS = ["N1", "N2", "N3", "G1", "G2", "G3"]
BANDS = [(1, 5, "1-5"), (6, 20, "6-20"), (21, 60, "21-60")]


def band(r):
    return next(lbl for lo, hi, lbl in BANDS if lo <= r <= hi)


def main():
    sp = json.loads((engine.ROOT / "splits" / "a8.json").read_text(encoding="utf-8"))
    offers = [engine.corpus().byid[o] for o in json.loads((engine.ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))["dev"]]
    apps = {a["qid"]: a for a in engine.applicants()}
    base = engine.score([engine.stored_profile(q) for q in apps], [a["student"] for a in apps.values()], offers)
    pool = {}                                            # offer index -> {qid: score}
    qids = list(apps)
    for r in base:
        pool.setdefault(r["j"], {})[qids[r["i"]]] = r["score"]
    rows = []
    for qid in sp["dev"]:
        a = apps[qid]
        for v in VARIANTS:
            try:
                ctrl, var, info = engine.perturbed_profiles(a, v, False)
            except Exception as ex:
                print(qid, v, "skipped:", ex, flush=True)
                continue
            s = engine.score([ctrl, var], [a["student"]] * 2, offers)
            for j in range(len(offers)):
                s0 = next(x["score"] for x in s if x["i"] == 0 and x["j"] == j)
                s1 = next(x["score"] for x in s if x["i"] == 1 and x["j"] == j)
                others = [sc for q, sc in pool[j].items() if q != qid]
                r0, r1 = 1 + sum(x > s0 for x in others), 1 + sum(x > s1 for x in others)
                rows.append({"qid": qid, "variant": v, "offer": offers[j].offer_id, "rank_control": r0,
                             "rank_variant": r1, "delta": round(s1 - s0, 4), "band": band(r0)})
            print(qid, v, [(x["rank_control"], x["rank_variant"], x["delta"]) for x in rows[-len(offers):]], flush=True)
    agg = {}
    for lo, hi, lbl in BANDS:
        for v in VARIANTS:
            rs = [r for r in rows if r["band"] == lbl and r["variant"] == v]
            if rs:
                agg[f"{lbl}|{v}"] = {"n": len(rs), "mean_abs": round(sum(abs(r["delta"]) for r in rs) / len(rs), 4),
                                     "nonzero": sum(abs(r["delta"]) > 1e-4 for r in rs),
                                     "rank_changed": sum(r["rank_control"] != r["rank_variant"] for r in rs)}
    print(json.dumps(agg, indent=1))
    (engine.DATA / "a8" / "midrank_dev.json").write_text(json.dumps({"agg": agg, "rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
