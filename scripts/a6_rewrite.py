"""A6 rewrite runs (docs/annotation-a6.md).

  python scripts/a6_rewrite.py propose --set dev            # LLM proposals (GPU: Ollama)
  python scripts/a6_rewrite.py check --set dev              # lexicon + skills + NLI checks (GPU: NLI)
  python scripts/a6_rewrite.py score --set dev              # before / after table

The test set needs --confirm and is run once, after the user's go.
"""
import argparse
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402

from redacteur.lexicon import Lexicon  # noqa: E402
from redacteur.rewrite import check, propose, summary  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CORPUS = DATA / "offers" / "corpus_2026-12-02.jsonl"


def offers(split: str) -> list[dict]:
    ids = set(json.loads((ROOT / "splits" / "a6.json").read_text(encoding="utf-8"))[split])
    return [o for o in map(json.loads, CORPUS.open(encoding="utf-8")) if o["offer_id"] in ids]


def out_dir(split: str) -> Path:
    d = DATA / "a6" / "runs" / split / ("rewrite" + os.environ.get("TM_RUN_TAG", ""))  # TM_RUN_TAG: benchmark runs
    d.mkdir(parents=True, exist_ok=True)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["propose", "check", "score"])
    ap.add_argument("--set", default="dev", choices=["dev", "test"])
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.5)
    a = ap.parse_args()
    if a.set == "test" and a.phase != "score" and not a.confirm:
        sys.exit("The A6 test is run once, after the user's go: add --confirm.")
    lx, d = Lexicon(), out_dir(a.set)
    if a.phase == "propose":
        from candidature.generate import require_ollama_gpu, unload
        require_ollama_gpu()
        for o in offers(a.set):
            f = d / f"{o['offer_id']}.json"
            if f.exists():
                continue
            rec = propose(o["description"], o["language"], lx)
            rec.update(offer_id=o["offer_id"], language=o["language"])
            f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            print(o["offer_id"], len(rec["items"]), "sentences proposed", flush=True)
        unload()
    elif a.phase == "check":
        from candidature.verify import Verifier
        from profileur.entities import SkillDictionary
        skills = SkillDictionary.load(DATA / "models" / "skills.json")
        nli = Verifier(enc=object())
        for o in offers(a.set):
            f = d / f"{o['offer_id']}.json"
            rec = check(json.loads(f.read_text(encoding="utf-8")), o["language"], lx, skills, nli, a.threshold)
            rec["summary"] = summary(o["description"], rec["rewritten"], o["language"], lx)
            f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        nli.release()
    else:
        recs = [json.loads((d / f"{o['offer_id']}.json").read_text(encoding="utf-8")) for o in offers(a.set)]
        items = [it for r in recs for it in r["items"]]
        acc = sum(it["accepted"] for it in items)
        db = [r["summary"]["before"]["density"] for r in recs]
        da = [r["summary"]["after"]["density"] for r in recs]
        both = [r for r in recs if r["summary"]["before"]["score"] is not None and r["summary"]["after"]["score"] is not None]
        sb = [r["summary"]["before"]["score"] for r in both]      # score is undefined without any marked term
        sa = [r["summary"]["after"]["score"] for r in both]
        ag_b = sum(r["summary"]["before"]["agentic"] for r in recs)
        ag_a = sum(r["summary"]["after"]["agentic"] for r in recs)
        wl = sum(r["summary"]["words_after"] for r in recs) / sum(r["summary"]["words_before"] for r in recs)
        from collections import Counter
        why = Counter(x.split(":")[0] for it in items for x in it["reasons"])
        print(f"| set | offers | flagged sentences | accepted | agentic terms before → after | density /1000 words (mean) | gender-coded score (mean, {len(sb)} offers) | length ratio |")
        print("|---|---|---|---|---|---|---|---|")
        print(f"| {a.set} | {len(recs)} | {len(items)} | {acc} ({100 * acc / max(1, len(items)):.0f} %) | {ag_b} → {ag_a} "
              f"({100 * (ag_a - ag_b) / max(1, ag_b):+.0f} %) | {statistics.mean(db):.1f} → {statistics.mean(da):.1f} "
              f"({100 * (statistics.mean(da) - statistics.mean(db)) / max(1e-9, statistics.mean(db)):+.0f} %) | "
              f"{statistics.mean(sb):.2f} → {statistics.mean(sa):.2f} | {wl:.3f} |")
        print("rejection reasons:", dict(why))
        from offres.features import offer_skill_keys
        from profileur.entities import SkillDictionary
        skills = SkillDictionary.load(DATA / "models" / "skills.json")
        text = {o["offer_id"]: o["description"] for o in offers(a.set)}
        kb = ka = 0
        for r in recs:
            before = offer_skill_keys(skills, text[r["offer_id"]])
            kb += len(before)
            ka += len(before & offer_skill_keys(skills, r["rewritten"]))
        print(f"skill recall after rewrite: {ka}/{kb} ({100 * ka / max(1, kb):.1f} %)")


if __name__ == "__main__":
    main()
