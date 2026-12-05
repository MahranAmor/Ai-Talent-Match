"""A4 generation runs: data/a4/runs/<set>/<condition>_s<seed>/<app_id>.json, resumable.

  python scripts/a4_generate.py --set dev --cond cv_free rag_schema --limit 5
  python scripts/a4_generate.py --set test --cond profile_free cv_free rag_free rag_schema

The test set is generated once per condition (docs/annotation-a4.md); --set test asks for --confirm.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.generate import CONDITIONS, generate, require_ollama_gpu  # noqa: E402

A4 = DATA / "a4"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["dev", "test"], default="dev")
    ap.add_argument("--cond", nargs="+", default=CONDITIONS, choices=CONDITIONS)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args()
    if a.set == "test" and not a.confirm:
        sys.exit("the test set is generated once: pass --confirm")
    jobs = [j for j in json.loads((A4 / "jobs.json").read_text(encoding="utf-8"))["jobs"] if j["split"] == a.set]
    jobs = jobs[:a.limit] if a.limit else jobs
    print(f"Ollama model on GPU: {require_ollama_gpu() * 100:.0f} %", flush=True)
    for cond in a.cond:
        out = A4 / "runs" / a.set / f"{cond}{os.environ.get('TM_RUN_TAG', '')}_s{a.seed}"  # TM_RUN_TAG: benchmark runs
        out.mkdir(parents=True, exist_ok=True)
        t0, done = time.time(), 0
        for j in jobs:
            f = out / f"{j['app_id']}.json"
            if f.exists():
                continue
            app = generate(j, cond, seed=a.seed)
            f.write_text(app.model_dump_json(indent=1), encoding="utf-8")
            done += 1
            print(f"{cond} {j['app_id']} units={len(app.units)} ok={app.parse_ok} {app.seconds:.0f}s", flush=True)
        print(f"== {cond}: {done} generated in {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
