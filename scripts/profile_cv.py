"""Profile CVs: python scripts/profile_cv.py file.pdf [...] [--date 2026-12-01] [--out DIR]

Writes <out>/<pdf stem>.json (default data/profiles_out/, gitignored) and prints a short summary.
"""
import argparse
import sys
from datetime import date
from pathlib import Path

from profileur.profile import ProfileError, profile_cv

ROOT = Path(__file__).resolve().parents[1]


def summary(p) -> str:
    out = [f"  name: {p.nom.valeur if p.nom else None} | city: {p.ville.valeur if p.ville else None} | email: {p.courriel.valeur if p.courriel else None} | "
           f"phone: {p.telephone.valeur if p.telephone else None} | links: {', '.join(p.liens)}",
           f"  months: work {p.mois_experience_total}, internships {p.mois_stage_total} (to {p.date_reference})"]
    for e in p.experiences:
        when = f"{e.debut.valeur if e.debut else '?'} -> {'now' if e.en_cours else (e.fin.valeur if e.fin else '?')}"
        out.append(f"  EXP {e.intitule.valeur!r} @ {e.employeur.valeur if e.employeur else None!r} {when}"
                   f"{' [internship]' if e.est_stage else ''}{' seniority=' + e.seniorite.valeur if e.seniorite else ''}"
                   f"{f' -> {e.intitule_normalise} (ISCO {e.code_isco})' if e.intitule_normalise else ''}")
    for f in p.formations:
        out.append(f"  EDU {f.diplome.valeur!r} @ {f.etablissement.valeur if f.etablissement else None!r} "
                   f"{f.debut.valeur if f.debut else '?'} -> {'now' if f.en_cours else (f.fin.valeur if f.fin else '?')}")
    tiers = {}
    for s in p.competences:
        tiers.setdefault(s.palier.value, []).append(
            s.libelle_brut + (f" [{s.esco_libelle}]" if s.esco_libelle else "") + (f" {s.mois_experience}m" if s.mois_experience else ""))
    for t, names in tiers.items():
        out.append(f"  {t} ({len(names)}): " + ", ".join(names[:14]) + (" ..." if len(names) > 14 else ""))
    out.append("  languages: " + ", ".join(f"{l.langue.valeur}={l.niveau.valeur if l.niveau else None}" for l in p.langues))
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+", type=Path)
    ap.add_argument("--date", type=date.fromisoformat, default=None, help="reference date (default: today)")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "profiles_out")
    ap.add_argument("--store", type=Path, default=None,
                    help="also write each stage's output to DIR/<sha256>/stage<N>.json (e.g. data/runs)")
    ap.add_argument("--rerank", action="store_true", help="link skills with the ESCO cross-encoder (about 2 min per CV on a CPU)")
    ap.add_argument("--github", action="store_true",
                    help="enrich with the public GitHub API (sends the CV's GitHub user name to api.github.com)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for pdf in args.pdfs:
        print(pdf.name)
        try:
            p = profile_cv(pdf, args.date, github=args.github, rerank=args.rerank or None, store=args.store)
        except ProfileError as e:
            print(f"  not profiled: {e.status.value}", file=sys.stderr)
            continue
        (args.out / f"{pdf.stem}.json").write_text(p.model_dump_json(indent=1), encoding="utf-8")
        print(summary(p))


if __name__ == "__main__":
    main()
