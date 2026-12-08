"""A7 recruiter summaries on DEV pairs only (splits/a7.json "dev"; the test offers are spent).

Counts, per summary: sentences written, sentences kept after the NLI check (and rewrite), empty
summaries, and kept sentences with a forbidden subject ("le candidat", "il", "elle", "he", ...).

  python scripts/a7_summary_dev.py TAG [N_PER_OFFER]     # writes data/a7/summary_dev_<TAG>.json
"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from service import engine  # noqa: E402

SUBJECT_I = re.compile(r"\bI\b")       # "I" only in capitals: a lone lowercase i is not a pronoun


def subject(t: str) -> bool:
    return bool(re.search(r"\b(?:le candidat|la candidate|the candidate|il|elle|he|she|je|my|mon|mes)\b|\bj['’]", t, re.I)
                or SUBJECT_I.search(t))


def main():
    tag = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    split = json.loads((engine.ROOT / "splits" / "a7.json").read_text(encoding="utf-8"))["dev"]
    c = engine.corpus()
    rows = []
    for oid, v in split.items():
        for qid in v["applicants"][:n]:
            t = time.time()
            text, units = engine.summary(engine.stored_profile(qid), c.byid[oid])
            kept = [u for u in units if u.supported]
            rows.append({"offer": oid, "qid": qid, "written": len(units), "kept": len(kept),
                         "subject": sum(subject(u.texte) for u in kept),
                         "rewritten": sum(u.rewritten_from is not None for u in units),
                         "text": text, "seconds": round(time.time() - t, 1)})
            print(qid, oid, rows[-1]["written"], rows[-1]["kept"], rows[-1]["subject"], flush=True)
    k = len(rows)
    agg = {"pairs": k, "empty": sum(r["kept"] == 0 for r in rows),
           "mean_written": sum(r["written"] for r in rows) / k, "mean_kept": sum(r["kept"] for r in rows) / k,
           "kept_2_3": sum(2 <= r["kept"] <= 3 for r in rows), "with_subject": sum(r["subject"] > 0 for r in rows),
           "mean_seconds": sum(r["seconds"] for r in rows) / k}
    print(json.dumps(agg, indent=1))
    (engine.DATA / "a7" / f"summary_dev_{tag}.json").write_text(json.dumps({"agg": agg, "rows": rows}, ensure_ascii=False, indent=1),
                                                                 encoding="utf-8")


if __name__ == "__main__":
    main()
