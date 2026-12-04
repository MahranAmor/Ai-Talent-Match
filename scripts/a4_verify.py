"""Run the NLI verifier on a generation run; with --fix, also build the verified condition.

  python scripts/a4_verify.py data/a4/runs/dev/cv_free_s42 [more runs]       # flags only, in place
  python scripts/a4_verify.py data/a4/runs/dev/rag_schema_s42 --fix          # -> rag_schema+nli_s42

--fix: flagged units are rewritten once by the LLM from their evidence, checked again, and removed if
they still fail. The GPU holds either the LLM or BGE-M3 + NLI, so the phases run one after the other.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from autolabel import DATA  # noqa: E402
from candidature.generate import require_ollama_gpu, unload  # noqa: E402
from candidature.schema import Application, Passage  # noqa: E402
from candidature.verify import Verifier, rewrite  # noqa: E402

A4 = DATA / "a4"


def load(run: Path) -> dict[str, Application]:
    return {f.stem: Application.model_validate_json(f.read_text(encoding="utf-8")) for f in sorted(run.glob("*.json"))}


def save(run: Path, apps: dict[str, Application]) -> None:
    run.mkdir(parents=True, exist_ok=True)
    for k, a in apps.items():
        (run / f"{k}.json").write_text(a.model_dump_json(indent=1), encoding="utf-8")


def passages(job):
    return [Passage(**p) for p in job["cv_passages"]], [Passage(**p) for p in job["offer_passages"]]


def nli_run(r: Path) -> Path:
    """rag_schema_s42 -> rag_schema+nli_s42"""
    cond, seed = r.name.rsplit("_s", 1)
    return r.parent / f"{cond}+nli_s{seed}"


def rate(apps) -> str:
    units = [u for a in apps.values() for u in a.kept()]
    bad = sum(not u.supported for u in units)
    return f"{bad}/{len(units)} unsupported by NLI = {bad / max(len(units), 1) * 100:.1f} %"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--fix", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.7)
    a = ap.parse_args()
    jobs = {j["app_id"]: j for j in json.loads((A4 / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
    try:
        unload()
    except Exception:
        pass
    v = Verifier(threshold=a.threshold)
    runs = {r: load(r) for r in a.runs}
    for r, apps in runs.items():
        for k, app in apps.items():
            v.check(app.units, *passages(jobs[k]))
        save(r, apps)
        print(f"{r.name}: {rate(apps)}", flush=True)
    if not a.fix:
        return
    v.release()
    require_ollama_gpu()
    for r, apps in runs.items():
        out = nli_run(r)
        if out.exists():
            shutil.rmtree(out)
        flagged = 0
        for k, app in apps.items():
            app.condition += "+nli"
            cv, _ = passages(jobs[k])
            for u in app.units:
                if not u.supported:
                    flagged += 1
                    new = rewrite(u, cv, app.lang)
                    u.rewritten_from, u.texte = u.texte, new
                    if not new:
                        u.removed = True
        save(out, apps)
        print(f"{out.name}: {flagged} units rewritten", flush=True)
    unload()
    v = Verifier(threshold=a.threshold)
    for r in runs:
        out = nli_run(r)
        apps = load(out)
        for k, app in apps.items():
            redo = [u for u in app.units if u.rewritten_from is not None and not u.removed]
            v.check(redo, *passages(jobs[k]))
            for u in redo:
                u.removed = not u.supported
        save(out, apps)
        removed = sum(u.removed for x in apps.values() for u in x.units)
        print(f"{out.name}: {rate(apps)}, {removed} units removed", flush=True)


if __name__ == "__main__":
    main()
