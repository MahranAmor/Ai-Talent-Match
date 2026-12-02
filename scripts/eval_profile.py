"""Evaluate the assembled profile (stage 5 and everything before it) on development data.

Synthetic dev CVs (T00 dev profiles, varied T05-T06, French and English) against their JSON profiles:
- experiences and formations: found when the dates match (start and end month, or year when the
  CV gives a year); for those, title / employer / degree / school agree when one contains the other
  (case and accents ignored), and the internship flag agrees;
- months of work and of internships: the union of the JSON periods, computed the same way;
- skill tiers: skills of an experience's Stack line should be "demontre"; listed skills that no
  entry, project or summary of the JSON names should be "declare";
- invariants (spec 8.2) on every profile, real dev CVs included.
Real dev CVs have no answers: their profiles are summarised for a check by eye.
Writes reports/stage5.md. The reference date is fixed, so "present" means the same on both sides.
"""
import json
import re
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from autolabel import DATA, cases, real_files
from profile_cv import summary
from profileur.entities import _fold, _key
from profileur.extract import Status, extract
from profileur.profile import INTERNSHIP, Profiler, union_months
from profileur.schema import Palier, check_invariants

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "stage5.md"
REFERENCE = date(2026, 12, 1)


def ym(value: str | None, end: bool):
    if value in (None, "present"):
        return (REFERENCE.year, REFERENCE.month) if end and value == "present" else None
    parts = value.split("-")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else (12 if end else 1)


def same(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    a, b = _key(a), _key(b)
    return a in b or b in a


def pred_ym(d, end: bool):
    if d is None:
        return None
    return (d.valeur.year, d.valeur.month) if d.precision.value != "annee" else (d.valeur.year, 12 if end else 1)


def main() -> None:
    t0 = time.time()
    profiler = Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")
    st = defaultdict(lambda: defaultdict(float))
    problems = []
    for source in ("synthetic", "varied"):
        for group, pdf, pid, lang, _ in cases(source, ["dev"]):
            group = "T00 dev" if source == "synthetic" else group
            base = DATA / "data" / "profiles" if source == "synthetic" else DATA / "varied" / "data" / "profiles_varied"
            gold = json.loads((base / f"{pid}.json").read_text(encoding="utf-8"))
            doc = extract(pdf)
            if doc.status is not Status.OK:
                continue
            p = profiler.profile_document(doc, REFERENCE)
            s = st[group]
            s["cvs"] += 1
            s["invariants_ok"] += not check_invariants(p)

            # Experiences, matched by dates
            g_work, g_intern = [], []
            for x in gold["experience"]:
                s["exp_gold"] += 1
                period = (ym(x["start"], False), ym(x["end"], True))
                intern = bool(INTERNSHIP.search(_fold(x["role"][lang])))
                (g_intern if intern else g_work).append(period)
                match = next((e for e in p.experiences
                              if (pred_ym(e.debut, False), (REFERENCE.year, REFERENCE.month) if e.en_cours and not e.fin
                                  else pred_ym(e.fin, True)) == period), None)
                if match is None:
                    problems.append(f"- {group} {pdf.name}: experience {x['role'][lang]!r} {x['start']}..{x['end']} not found")
                    continue
                s["exp_found"] += 1
                s["exp_title"] += same(match.intitule.valeur, x["role"][lang])
                s["exp_employer"] += same(match.employeur.valeur if match.employeur else None, x["company"])
                s["exp_intern"] += match.est_stage == intern
            s["exp_pred"] += len(p.experiences)
            for e in p.experiences:
                if not any(same(e.intitule.valeur, x["role"][lang]) for x in gold["experience"]):
                    problems.append(f"- {group} {pdf.name}: extra or wrong experience title {e.intitule.valeur!r}")

            # Formations, matched by end date (a year may stand alone)
            for x in gold["education"]:
                s["edu_gold"] += 1
                end = ym(x["end"], True)
                match = next((f for f in p.formations if pred_ym(f.fin, True) in (end, (end[0], 12) if end else None)), None)
                if match is None:
                    problems.append(f"- {group} {pdf.name}: formation {x['degree'][lang]!r} ending {x['end']} not found")
                    continue
                s["edu_found"] += 1
                s["edu_degree"] += same(match.diplome.valeur, x["degree"][lang])
                s["edu_school"] += same(match.etablissement.valeur if match.etablissement else None, x["institution"][lang])
            s["edu_pred"] += len(p.formations)

            # Months
            for name, periods, got in (("work", g_work, p.mois_experience_total), ("intern", g_intern, p.mois_stage_total)):
                want = union_months([q for q in periods if q[0] and q[1]]) or 0
                got = got or 0
                s[f"{name}_exact"] += got == want
                s[f"{name}_abs"] += abs(got - want)
                if got != want:
                    problems.append(f"- {group} {pdf.name}: {name} months {got}, expected {want}")

            # Tiers
            by_key = {}
            for sk in p.competences:
                for sp in sk.spans:
                    by_key.setdefault(_key(sp.text), sk.palier)
            stack = {_key(t) for x in gold["experience"] for t in x.get("stack") or []}
            listed = {_key(t) for g in gold["skills"] for t in g["items"][lang]}
            # Everything else the CV says: entries, projects, summary (a skill named there is not list-only)
            other = " ".join(_key(json.dumps([gold[k] for k in ("experience", "projects", "education", "summary",
                                                                 "headline", "tagline") if gold.get(k)],
                                             ensure_ascii=False)).replace("*", " ").split())
            for k in stack:
                if k in by_key:
                    s["stack_n"] += 1
                    s["stack_ok"] += by_key[k] is Palier.DEMONTRE
            for k in (k for k in listed if not re.search(rf"(?<![\w]){re.escape(k)}(?![\w])", other)):
                if k in by_key:
                    s["list_n"] += 1
                    s["list_ok"] += by_key[k] is Palier.DECLARE

    pct = lambda a, b: f"{a / b:.3f}" if b else "-"
    groups = sorted(st)
    lines = ["# Stage 5: the assembled profile", "",
             f"Development data only. Reference date {REFERENCE}. Experiences and formations are found when their",
             "dates match the JSON profile; names agree when one contains the other.", "",
             "| Group | CVs | Invariants OK | Experiences found | precision (found / predicted) | title | employer | "
             "internship flag | Formations found | degree | school | Work months exact (mean abs. error) | "
             "Internship months exact (mean abs. error) | Stack skill -> demontre | List-only skill -> declare |",
             "|---|" + "---|" * 14]
    for g in groups:
        s = st[g]
        lines.append(
            f"| {g} | {s['cvs']:.0f} | {pct(s['invariants_ok'], s['cvs'])} | {pct(s['exp_found'], s['exp_gold'])} | "
            f"{pct(s['exp_found'], s['exp_pred'])} | {pct(s['exp_title'], s['exp_found'])} | "
            f"{pct(s['exp_employer'], s['exp_found'])} | {pct(s['exp_intern'], s['exp_found'])} | "
            f"{pct(s['edu_found'], s['edu_gold'])} | {pct(s['edu_degree'], s['edu_found'])} | "
            f"{pct(s['edu_school'], s['edu_found'])} | {pct(s['work_exact'], s['cvs'])} ({s['work_abs'] / s['cvs']:.1f}) | "
            f"{pct(s['intern_exact'], s['cvs'])} ({s['intern_abs'] / s['cvs']:.1f}) | {pct(s['stack_ok'], s['stack_n'])} | "
            f"{pct(s['list_ok'], s['list_n'])} |")
    lines += ["", f"## Problems ({len(problems)}, first 60)", ""] + problems[:60]
    lines += ["", "## Real dev CVs (no answers: check by eye)", ""]
    for pdf in real_files("dev"):
        doc = extract(pdf)
        p = profiler.profile_document(doc, REFERENCE)
        errors = check_invariants(p)
        lines += [f"- **{pdf.name}** (invariants: {'OK' if not errors else errors[:3]})", "```", summary(p), "```"]
    lines += ["", f"Evaluated in {time.time() - t0:.0f}s.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
