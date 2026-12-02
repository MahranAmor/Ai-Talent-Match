"""Evaluate job titles -> ESCO occupations -> ISCO-08 (spec 6.4, target: ISCO 3 digits >= 0.80).

Data: data/esco/eval/title_pool.json + title_gold.json (scripts/build_title_set.py, decided by
Claude, development data). Each title is linked as the profile does it (profileur.profile.
rank_occupations): without its seniority or internship words, exact label or the 20 best by label
similarity, reranked by the CV's ESCO skills that the occupation lists.
Scores: the chosen occupation's ISCO sub-major group (3 digits) and unit group (4 digits) against
the accepted occupations; occupation acc@1. "Not a title" items are counted apart.
The skill weight and the threshold under which a title stays unlinked are chosen on these titles
and saved to data/models/esco_link.json: these are development figures, not a held-out result.
Writes reports/stage4_titles.md.
"""
import json
from pathlib import Path

from autolabel import DATA
from profileur.link_esco import EscoLinker, resolve_model
from profileur.profile import rank_occupations

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "stage4_titles.md"
CONFIG = DATA / "models" / "esco_link.json"
WEIGHTS = [0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.12]


def main() -> None:
    pool = json.loads((DATA / "esco" / "eval" / "title_pool.json").read_text(encoding="utf-8"))
    gold = json.loads((DATA / "esco" / "eval" / "title_gold.json").read_text(encoding="utf-8"))
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    path = DATA / "esco" / "esco_occupations.jsonl"
    occ_rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    encoder = resolve_model(config["model"], DATA / "models")  # the encoder the profile uses
    linker = EscoLinker(path, DATA / "models", encoder)
    index = {u: j for j, (u, _) in enumerate(linker.concepts)}
    code_of = {r["uri"]: r["code"] for r in occ_rows}
    by_code = {c: u for u, c in code_of.items()}
    related = {index[r["uri"]]: (set(r["essential_skills"]), set(r["optional_skills"])) for r in occ_rows}

    # The entry's skills, linked to ESCO skills as the profile links them
    skill_linker = EscoLinker(DATA / "esco" / "esco_skills.jsonl", DATA / "models", encoder,
                              threshold=config["nil_threshold"])
    names = sorted({s for t in pool for s in t["cv_skills"]})
    uri_of = {r.mention: r.esco_uri for r in skill_linker.link(names) if r.esco_uri}
    skill_sets = [{uri_of[s] for s in t["cv_skills"] if s in uri_of} for t in pool]  # the whole CV's ESCO skills
    queries = [t["query"] for t in pool]

    for t in pool:
        g = gold[t["id"]]
        assert g == "not_title" or all(c in by_code for c in g), f"{t['id']}: unknown code in {g}"

    todo = [i for i, q in enumerate(queries) if q]  # an empty query names no job: left unlinked
    def run(weight, threshold):
        ranked = dict(zip(todo, rank_occupations(linker, [queries[i] for i in todo], [skill_sets[i] for i in todo],
                                                 related, weight)))
        picks = [ranked.get(i, (0, -1.0)) for i in range(len(pool))]
        s = {"n": 0, "isco3": 0, "isco4": 0, "acc1": 0, "unlinked": 0, "noise": 0, "noise_unlinked": 0, "errors": []}
        for t, (j, score) in zip(pool, picks):
            g = gold[t["id"]]
            linked = score >= threshold
            if g == "not_title":
                s["noise"] += 1
                s["noise_unlinked"] += not linked
                continue
            s["n"] += 1
            code = code_of[linker.concepts[j][0]]
            ok3 = linked and code[:3] in {c[:3] for c in g}
            s["isco3"] += ok3
            s["isco4"] += linked and code[:4] in {c[:4] for c in g}
            s["acc1"] += linked and code in g
            s["unlinked"] += not linked
            if not ok3:
                got = f"{linker.concepts[j][1]} ({code})" if linked else "unlinked"
                want = " / ".join(f"{linker.concepts[index[by_code[c]]][1]} ({c})" for c in g)
                s["errors"].append(f"- `{t['title']}` (CV skills in ESCO: {len(skill_sets[pool.index(t)])}): "
                                   f"got {got}, label similarity {score:.3f}; expected {want}")
        return s

    results = {(w, th): run(w, th) for w in WEIGHTS for th in (0.0, 0.83, 0.84, 0.85, 0.86)}
    (bw, bt), best = max(results.items(), key=lambda kv: (kv[1]["isco3"], kv[1]["noise_unlinked"], -kv[0][0], -kv[0][1]))
    config["occupation_threshold"], config["occupation_skill_weight"] = bt, bw
    CONFIG.write_text(json.dumps(config, indent=1), encoding="utf-8")

    pct = lambda a, b: f"{a / b:.3f}" if b else "-"
    base = results[(0.0, 0.0)]
    lines = ["# Stage 4: job titles -> ESCO occupations -> ISCO-08", "",
             f"{base['n']} job titles (synthetic dev roles in French and English, and the titles found in the real",
             f"dev CVs) and {base['noise']} extracted \"titles\" that are not job titles (\"Stage d'été\", \"Technical Internship\").",
             "Answers decided by Claude (docs/annotation-stage4.md); titles linked without seniority words.",
             "The skill weight and threshold are chosen on these titles: development figures.", "",
             "| Skill weight | ISCO 3 digits (no threshold) | ISCO 4 digits | Occupation acc@1 |", "|---|---|---|---|"]
    for w in WEIGHTS:
        r = results[(w, 0.0)]
        lines.append(f"| {w} | {pct(r['isco3'], r['n'])} | {pct(r['isco4'], r['n'])} | {pct(r['acc1'], r['n'])} |")
    lines += ["", f"Chosen: skill weight **{bw}**, threshold **{bt}**: ISCO 3 digits **{pct(best['isco3'], best['n'])}** "
                  f"(target >= 0.80), 4 digits {pct(best['isco4'], best['n'])}, {best['unlinked']} real titles left unlinked, "
                  f"{best['noise_unlinked']}/{best['noise']} non-titles left unlinked.", "", "## Errors (chosen setting)", ""]
    lines += best["errors"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
