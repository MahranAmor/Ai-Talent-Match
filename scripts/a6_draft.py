"""A6 draft runs: brief → structured offer → rewrite step (docs/annotation-a6.md).

  python scripts/a6_draft.py draft --set dev     # briefs, drafts and rewrite proposals (GPU: Ollama)
  python scripts/a6_draft.py check --set dev     # rewrite checks on the drafts (GPU: NLI)
  python scripts/a6_draft.py score --set dev     # brief facts present, gender-coded score with / without rewrite

The test set needs --confirm and is run once, after the user's go.
"""
import argparse
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from a6_rewrite import offers  # noqa: E402
from autolabel import DATA  # noqa: E402

from redacteur.draft import brief, draft, facts, render  # noqa: E402
from redacteur.lexicon import Lexicon  # noqa: E402
from redacteur.rewrite import check, propose, summary  # noqa: E402


def out_dir(split: str) -> Path:
    d = DATA / "a6" / "runs" / split / ("draft" + os.environ.get("TM_RUN_TAG", ""))  # TM_RUN_TAG: benchmark runs
    d.mkdir(parents=True, exist_ok=True)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["draft", "check", "score"])
    ap.add_argument("--set", default="dev", choices=["dev", "test"])
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.5)
    a = ap.parse_args()
    if a.set == "test" and a.phase != "score" and not a.confirm:
        sys.exit("The A6 test is run once, after the user's go: add --confirm.")
    from profileur.entities import SkillDictionary
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    lx, d = Lexicon(), out_dir(a.set)
    if a.phase == "draft":
        from candidature.generate import require_ollama_gpu, unload
        require_ollama_gpu()
        for o in offers(a.set):
            f = d / f"{o['offer_id']}.json"
            if f.exists():
                continue
            b = brief(o, skills)
            dr = draft(b)
            text = render(b, dr)
            rw = propose(text, b["language"], lx)
            f.write_text(json.dumps({"brief": b, "draft": dr, "text": text, "rewrite": rw},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
            print(o["offer_id"], len(rw["items"]), "sentences proposed", flush=True)
        unload()
    elif a.phase == "check":
        from candidature.verify import Verifier
        nli = Verifier(enc=object())
        for o in offers(a.set):
            f = d / f"{o['offer_id']}.json"
            r = json.loads(f.read_text(encoding="utf-8"))
            lang = r["brief"]["language"]
            r["rewrite"] = check(r["rewrite"], lang, lx, skills, nli, a.threshold)
            r["summary"] = summary(r["text"], r["rewrite"]["rewritten"], lang, lx)
            r["facts_draft"] = facts(r["brief"], r["text"], skills)
            r["facts_final"] = facts(r["brief"], r["rewrite"]["rewritten"], skills)
            f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        nli.release()
    else:
        rs = [json.loads((d / f"{o['offer_id']}.json").read_text(encoding="utf-8")) for o in offers(a.set)]
        def share(key, kind=None):
            fs = [x for r in rs for x in r[key] if kind is None or x["fact"] == kind]
            return f"{sum(x['ok'] for x in fs)}/{len(fs)} ({100 * sum(x['ok'] for x in fs) / max(1, len(fs)):.1f} %)"
        print(f"| set | drafts | brief facts in draft | after rewrite | title | contract | city | skills |")
        print("|---|---|---|---|---|---|---|---|")
        print(f"| {a.set} | {len(rs)} | {share('facts_draft')} | {share('facts_final')} | {share('facts_final', 'title')} "
              f"| {share('facts_final', 'contract')} | {share('facts_final', 'city')} | {share('facts_final', 'skill')} |")
        sb = [r["summary"]["before"]["score"] for r in rs if r["summary"]["before"]["score"] is not None]
        sa = [r["summary"]["after"]["score"] for r in rs if r["summary"]["after"]["score"] is not None]
        ag = (sum(r["summary"]["before"]["agentic"] for r in rs), sum(r["summary"]["after"]["agentic"] for r in rs))
        co = (sum(r["summary"]["before"]["communal"] for r in rs), sum(r["summary"]["after"]["communal"] for r in rs))
        print(f"\nagentic terms draft → after rewrite: {ag[0]} → {ag[1]}; communal: {co[0]} → {co[1]}")
        print(f"gender-coded score, mean: draft {statistics.mean(sb) if sb else float('nan'):.2f} ({len(sb)} drafts with hits)"
              f" → after rewrite {statistics.mean(sa) if sa else float('nan'):.2f} ({len(sa)})")
        print("density /1000 words, mean: draft "
              f"{statistics.mean(r['summary']['before']['density'] for r in rs):.1f} → "
              f"{statistics.mean(r['summary']['after']['density'] for r in rs):.1f}")
        print("words per draft, mean:", round(statistics.mean(r["summary"]["words_before"] for r in rs)))


if __name__ == "__main__":
    main()
