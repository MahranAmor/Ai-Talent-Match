"""A4 résumé fallback on DEV applications only (data/a4/runs/dev/rag_schema+nli_s42; the test set is spent).

For each dev application whose résumé section is empty after the NLI check, builds the factual fallback
(engine.resume_fallback) and reports how many sentences it keeps. No LLM call: the NLI check only.

  python scripts/a4_fallback_dev.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from candidature.schema import Passage  # noqa: E402
from service import engine  # noqa: E402


def main():
    jobs = {j["app_id"]: j for j in json.loads((engine.DATA / "a4" / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    c = engine.corpus()
    rows = []
    for f in sorted((engine.DATA / "a4" / "runs" / "dev" / "rag_schema+nli_s42").glob("*.json")):
        app = json.loads(f.read_text(encoding="utf-8"))
        kept = [u for u in app["units"] if u["section"] == "resume" and not u["removed"]]
        if kept:
            continue
        j = jobs[app["app_id"]]
        p = engine.stored_profile(j["qid"])
        cvp = [Passage(**x) for x in j["cv_passages"]]
        ofp = [Passage(**x) for x in j["offer_passages"]]
        out = engine.resume_fallback(p, c.byid[j["offer_id"]], cvp, ofp, app["lang"])
        rows.append({"app_id": app["app_id"], "kept": [(u.texte, round(u.p_entail, 3)) for u in out]})
        print(app["app_id"], len(out), [u.texte for u in out], flush=True)
    agg = {"empty_before": len(rows), "filled_after": sum(bool(r["kept"]) for r in rows),
           "sentences": sum(len(r["kept"]) for r in rows)}
    print(json.dumps(agg))
    (engine.DATA / "a4" / "fallback_dev.json").write_text(json.dumps({"agg": agg, "rows": rows}, ensure_ascii=False, indent=1),
                                                          encoding="utf-8")


if __name__ == "__main__":
    main()
