"""Final evaluation of the frozen A1 pipeline on real CVs against hand-written answers.

    python scripts/eval_final.py --group dev                 # development CVs (already open)
    python scripts/eval_final.py --group test --open-test    # the closed test CVs, once

Answers (written from each CV's text before the pipeline is run on it; the user did not label):
- dev:  data/incoming/labels/{headings,entities,profiles}.json
- test: data/incoming/labels/test/{headings,entities,profiles}.json (a separate folder, so that no
  development script, which reads the dev files, ever sees a test CV)
profiles.json: per CV, name, email, phone, city, github (the login the CV links to, in its
text or behind a clickable link; null if none), experiences (title, employer, start, end as
"YYYY-MM" / "YYYY" / "present", internship, isco: accepted ISCO-08 unit groups), formations
(degree, school, start, end) and languages (language, level).

Scores:
- stage 2: line accuracy and section-boundary F1 against the gold headings;
- stage 3: strict / partial F1 per entity type (job title, organisation, school, degree), on the
  pipeline's own section labels (what the profile uses);
- stage 4: ISCO-08 3-digit accuracy of the experiences found;
- stage 5 (spec 9.1, GitHub): profiles whose GitHub account is attached correctly, and wrong
  attachments;
- stage 5: contacts, experiences and formations found (matched by dates, else by name) with
  their fields, months of work and of internships, languages, invariants;
- end to end (spec 9.1), defined before the test CVs were opened: a profile is USABLE WITHOUT
  CORRECTION when the name is right, at least one experience is found with its right start and
  end month, at least five skills are linked to ESCO, and no answered field is wrong, missed or
  extra (contacts, experiences and their fields, formations and their fields, months of work and
  internships). Skills and their ESCO links have no answers here and are not judged;
- latency (spec 1: p95 under 15 s for a 2-page native CV): seconds per CV from the file to the
  profile, models already loaded, on this machine (CPU).
Before a test run: the code must be at tag a1-frozen-v1 and every model file must match
reports/frozen_models.md; the test set is then marked as opened and is not scored twice.
Writes reports/final_<group>.md (aggregate figures only) and, gitignored,
data/incoming/labels/<group>_errors.md (per-CV mistakes, which quote the CVs).
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import time
from datetime import date, datetime
from pathlib import Path

from autolabel import DATA, gold_labels, load, real_files
from overfit_check import in_scope, score as entity_score
from profileur.entities import EntityType, _fold, _key, extract_entities
from profileur.extract import Status, extract
from profileur.profile import Profiler, union_months
from profileur.schema import check_invariants
from profileur.segment import score as segment_score

ROOT = Path(__file__).resolve().parents[1]
LABELS = DATA / "incoming" / "labels"
REFERENCE = date(2026, 12, 1)
TAG = "a1-frozen-v1"
TYPES4 = ("JOB_TITLE", "ORGANIZATION", "SCHOOL", "DEGREE")


def answers_dir(group: str) -> Path:
    return LABELS if group == "dev" else LABELS / "test"


def check_frozen() -> None:
    """Stop unless the code is the frozen tag and the models are the frozen files."""
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    tag = subprocess.run(["git", "rev-parse", f"{TAG}^{{commit}}"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "src", "scripts"],
                           cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if not tag or head != tag or dirty:
        raise SystemExit(f"code is not the frozen {TAG} (HEAD {head[:7]}, tag {tag[:7]}, changes: {bool(dirty)})")
    for path, digest in re.findall(r"\| (\S+) \| [\d.]+ \| `([0-9a-f]{64})` \|",
                                   (ROOT / "reports" / "frozen_models.md").read_text(encoding="utf-8")):
        h = hashlib.sha256()
        with open(ROOT / path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        if h.hexdigest() != digest:
            raise SystemExit(f"{path} is not the frozen file")


def ym(value, end: bool):
    if value in (None, ""):
        return None
    if value == "present":
        return REFERENCE.year, REFERENCE.month
    parts = str(value).split("-")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else (12 if end else 1)


def pred_ym(d, end: bool):
    if d is None:
        return None
    return (d.valeur.year, d.valeur.month) if d.precision.value != "annee" else (d.valeur.year, 12 if end else 1)


def same(a, b) -> bool:
    """Names agree when one contains the other (case and accents ignored); two blanks agree."""
    if not a and not b:
        return True
    if not a or not b:
        return False
    a, b = _key(a), _key(b)
    return a in b or b in a


def match(gold: list[dict], pred: list, gold_name: str, pred_name) -> list[tuple[dict, object]]:
    """One-to-one: same start and end month first, then the same name."""
    pairs, free = [], list(pred)
    for rule in ("dates", "name"):
        for g in [g for g in gold if all(g is not x for x, _ in pairs)]:
            for p in free:
                if rule == "dates":
                    gp = (ym(g.get("start"), False), ym(g.get("end"), True))
                    pp = (pred_ym(p.debut, False), (REFERENCE.year, REFERENCE.month) if p.en_cours else pred_ym(p.fin, True))
                    ok = gp[1] is not None and gp == pp
                else:
                    ok = same(g.get(gold_name), pred_name(p))
                if ok:
                    pairs.append((g, p))
                    free.remove(p)
                    break
    return pairs


def entity_gold(doc, strings: dict, labels: list[str]):
    spans = []
    for typ, values in strings.items():
        for s in values:
            hits = [m.start() for m in re.finditer(re.escape(s), doc.text)
                    if (m.start() == 0 or not doc.text[m.start() - 1].isalnum())
                    and (m.end() == len(doc.text) or not doc.text[m.end()].isalnum())]
            hits = in_scope([(h, h + len(s), typ) for h in hits], doc, labels)
            if not hits:
                raise ValueError(f"{doc.source_name}: gold {typ} {s!r} not found in its sections")
            spans += hits
    return sorted(set(spans))


def quantile(values: list[float], q: float) -> float:
    """Nearest-rank quantile (no interpolation): with few CVs, p95 is the slowest or next-slowest."""
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, max(0, math.ceil(q * len(v)) - 1))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=["dev", "test"], required=True)
    ap.add_argument("--open-test", action="store_true", help="required for --group test")
    args = ap.parse_args()
    folder = answers_dir(args.group)
    if args.group == "test":
        if not args.open_test:
            raise SystemExit("the test CVs are closed: pass --open-test for the one final run")
        marker = folder / "OPENED.json"
        if marker.exists():
            raise SystemExit(f"the test set was already scored ({marker}): it is not scored twice")
        check_frozen()
    heads, ents, profs = (load(folder / f"{n}.json")["cvs"] for n in ("headings", "entities", "profiles"))
    files = [p for p in real_files(args.group) if p.name in profs]
    missing = [p.name for p in real_files(args.group) if p.name not in profs]
    if args.group == "test":
        marker.write_text(json.dumps({"opened": datetime.now().isoformat(timespec="seconds"), "tag": TAG,
                                      "cvs": [p.name for p in files]}, indent=1), encoding="utf-8")

    t0 = time.time()
    profiler = Profiler.load(DATA / "models", DATA / "esco" / "esco_skills.jsonl")
    seg_gold, seg_pred, ent_pairs, errors, seconds, pages = [], [], [], [], [], []
    c = {k: 0 for k in ("cvs", "invariants", "name", "email", "phone", "city", "g_exp", "p_exp", "m_exp", "title",
                        "employer", "intern", "start", "end", "isco_n", "isco_ok", "g_edu", "p_edu", "m_edu", "degree",
                        "school", "work_ok", "intern_ok", "work_err", "intern_err", "g_lang", "p_lang", "m_lang",
                        "usable", "gh_gold", "gh_ok", "gh_wrong")}
    for pdf in files:
        t_cv = time.perf_counter()
        doc = extract(pdf)
        if doc.status is Status.OK:
            p = profiler.profile_document(doc, REFERENCE)
            seconds.append(time.perf_counter() - t_cv)
            pages.append(doc.pages)
        n_errors = len(errors)
        if doc.status is not Status.OK:
            errors.append(f"- {pdf.name}: extraction {doc.status.value}")
            continue
        c["cvs"] += 1
        gl = gold_labels(doc, [(label, text) for text, label in heads[pdf.name]], sections=False)
        pl = profiler.crf.predict(doc)
        seg_gold.append(gl)
        seg_pred.append(pl)
        found = extract_entities(doc, pl, profiler.skills, profiler.ner).entities
        pred_spans = [(e.start, e.end, e.type.value) for e in found if e.type.value in TYPES4]
        ent_pairs.append((entity_gold(doc, ents.get(pdf.name, {}), gl), pred_spans))

        g = profs[pdf.name]
        bad = check_invariants(p)
        c["invariants"] += not bad
        log = lambda msg: errors.append(f"- {pdf.name}: {msg}")
        if bad:
            log(f"invariants broken: {bad[:3]}")
        for field, got, ok in (
                ("name", p.nom.valeur if p.nom else None, lambda a, b: bool(a and b) and _fold(a) == _fold(b)),
                ("email", p.courriel.valeur if p.courriel else None, lambda a, b: (a or "").lower() == (b or "").lower()),
                ("phone", p.telephone.valeur if p.telephone else None,
                 lambda a, b: re.sub(r"\D", "", a or "")[-8:] == re.sub(r"\D", "", b or "")[-8:]),
                ("city", p.ville.valeur if p.ville else None, lambda a, b: _fold(a or "") == _fold(b or ""))):
            if ok(got, g.get(field)):
                c[field] += 1
            else:
                log(f"{field}: expected {g.get(field)!r}, got {got!r}")

        from profileur.github import login_from_url
        got_gh = login_from_url(p.liens["github"].valeur) if "github" in p.liens else None
        want_gh = g.get("github")
        c["gh_gold"] += bool(want_gh)
        c["gh_ok"] += bool(want_gh) and (got_gh or "").lower() == want_gh.lower()
        if got_gh and (got_gh or "").lower() != (want_gh or "").lower():
            c["gh_wrong"] += 1
        if (got_gh or "").lower() != (want_gh or "").lower():
            log(f"github: expected {want_gh!r}, got {got_gh!r}")

        gx = g.get("experiences", [])
        pairs = match(gx, p.experiences, "title", lambda e: e.intitule.valeur)
        c["g_exp"], c["p_exp"], c["m_exp"] = c["g_exp"] + len(gx), c["p_exp"] + len(p.experiences), c["m_exp"] + len(pairs)
        for x, e in pairs:
            checks = {"title": same(x["title"], e.intitule.valeur),
                      "employer": same(x.get("employer"), e.employeur.valeur if e.employeur else None),
                      "intern": bool(x.get("internship")) == e.est_stage,
                      "start": ym(x.get("start"), False) == pred_ym(e.debut, False),
                      "end": ym(x.get("end"), True) == ((REFERENCE.year, REFERENCE.month) if e.en_cours else pred_ym(e.fin, True))}
            for k, v in checks.items():
                c[k] += v
                if not v:
                    log(f"experience {x['title']!r}: {k} wrong (got {e.intitule.valeur!r} @ "
                        f"{e.employeur.valeur if e.employeur else None!r}, {e.debut.valeur if e.debut else None} -> "
                        f"{'now' if e.en_cours else (e.fin.valeur if e.fin else None)}, internship {e.est_stage})")
            if x.get("isco"):
                c["isco_n"] += 1
                code = e.code_isco or ""
                hit = bool(code) and code[:3] in {i[:3] for i in x["isco"]}
                c["isco_ok"] += hit
                if not hit:
                    log(f"experience {x['title']!r}: ISCO {code or None} ({e.intitule_normalise}), expected {x['isco']}")
        for x in gx:
            if all(x is not y for y, _ in pairs):
                log(f"experience missed: {x['title']!r} ({x.get('start')} -> {x.get('end')})")
        for e in p.experiences:
            if all(e is not q for _, q in pairs):
                log(f"experience extra: {e.intitule.valeur!r}")

        gf = g.get("formations", [])
        fpairs = match(gf, p.formations, "degree", lambda f: f.diplome.valeur if f.diplome else None)
        c["g_edu"], c["p_edu"], c["m_edu"] = c["g_edu"] + len(gf), c["p_edu"] + len(p.formations), c["m_edu"] + len(fpairs)
        for x, f in fpairs:
            for k, ok in (("degree", same(x.get("degree"), f.diplome.valeur if f.diplome else None)),
                          ("school", same(x.get("school"), f.etablissement.valeur if f.etablissement else None))):
                c[k] += ok
                if not ok:
                    log(f"formation {x.get('degree')!r}: {k} wrong (got {f.diplome.valeur if f.diplome else None!r} @ "
                        f"{f.etablissement.valeur if f.etablissement else None!r})")
        for x in gf:
            if all(x is not y for y, _ in fpairs):
                log(f"formation missed: {x.get('degree')!r}")

        for kind, got in (("work", p.mois_experience_total), ("intern", p.mois_stage_total)):
            periods = [(ym(x.get("start"), False), ym(x.get("end"), True)) for x in gx
                       if bool(x.get("internship")) == (kind == "intern")]
            want = union_months([q for q in periods if q[0] and q[1]]) or 0
            c[f"{kind}_ok"] += (got or 0) == want
            c[f"{kind}_err"] += abs((got or 0) - want)
            if (got or 0) != want:
                log(f"months of {kind}: expected {want}, got {got or 0}")

        dated = any(ym(x.get("start"), False) == pred_ym(e.debut, False) and x.get("start") for x, e in pairs)
        linked = sum(1 for s in p.competences if s.esco_uri)
        usable = (len(errors) == n_errors and dated and linked >= 5)
        c["usable"] += usable
        if not usable and len(errors) == n_errors:
            log(f"not usable: dated experience found {dated}, ESCO-linked skills {linked}")

        gl_ = {_fold(l["language"]): l.get("level") for l in g.get("languages", [])}
        pl_ = {_fold(l.langue.valeur): (l.niveau.valeur if l.niveau else None) for l in p.langues}
        c["g_lang"], c["p_lang"], c["m_lang"] = c["g_lang"] + len(gl_), c["p_lang"] + len(pl_), c["m_lang"] + len(set(gl_) & set(pl_))

    n = c["cvs"]
    pct = lambda a, b: f"{a / b:.3f}" if b else "-"
    f1 = lambda m, gn, pn: pct(2 * m, gn + pn)
    seg = segment_score(seg_gold, seg_pred) if seg_gold else {}
    ent = entity_score(ent_pairs)
    lines = [f"# Final evaluation: real {args.group} CVs", "",
             f"Frozen pipeline ({TAG}), reference date {REFERENCE}. {n} CVs scored"
             + (f"; without answers: {', '.join(missing)}" if missing else "") + ".",
             "Answers written by Claude from each CV's text (the user did not label); "
             + ("these CVs were used during development: optimistic figures." if args.group == "dev"
                else "the test CVs were closed until this single run."), "",
             "| Stage | Measure | Score |", "|---|---|---|",
             f"| 1 | CVs extracted | {n}/{len(files)} |",
             f"| 2 | Line accuracy | {seg.get('accuracy', '-')} |",
             f"| 2 | Section boundary F1 | {seg.get('boundary_f1', '-')} |"]
    for typ in TYPES4:
        r = ent[typ]
        lines.append(f"| 3 | {typ}: strict F1 (partial F1), {r['gold']} gold | {r['strict'][2]:.3f} ({r['partial_f1']:.3f}) |")
    lines += [f"| 4 | ISCO-08 3 digits (experiences found) | {pct(c['isco_ok'], c['isco_n'])} ({c['isco_ok']}/{c['isco_n']}) |",
              f"| 5 | Invariants OK | {pct(c['invariants'], n)} |"]
    for k in ("name", "email", "phone", "city"):
        lines.append(f"| 5 | {k.capitalize()} | {pct(c[k], n)} |")
    lines += [f"| 5 | GitHub attached correctly (target >= 0.90) / wrong attachments | "
              f"{pct(c['gh_ok'], c['gh_gold'])} ({c['gh_ok']}/{c['gh_gold']}) / {c['gh_wrong']} |"]
    lines += [f"| 5 | Experiences: precision / recall / F1 | {pct(c['m_exp'], c['p_exp'])} / {pct(c['m_exp'], c['g_exp'])} / "
              f"{f1(c['m_exp'], c['g_exp'], c['p_exp'])} |"]
    for k, label in (("title", "title"), ("employer", "employer"), ("intern", "internship flag"),
                     ("start", "start month"), ("end", "end month")):
        lines.append(f"| 5 | Experience {label} (found ones) | {pct(c[k], c['m_exp'])} |")
    lines += [f"| 5 | Formations: precision / recall / F1 | {pct(c['m_edu'], c['p_edu'])} / {pct(c['m_edu'], c['g_edu'])} / "
              f"{f1(c['m_edu'], c['g_edu'], c['p_edu'])} |",
              f"| 5 | Formation degree / school (found ones) | {pct(c['degree'], c['m_edu'])} / {pct(c['school'], c['m_edu'])} |",
              f"| 5 | Months of work exact (mean abs. error) | {pct(c['work_ok'], n)} ({c['work_err'] / n if n else 0:.1f}) |",
              f"| 5 | Months of internships exact (mean abs. error) | {pct(c['intern_ok'], n)} ({c['intern_err'] / n if n else 0:.1f}) |",
              f"| 5 | Languages: precision / recall | {pct(c['m_lang'], c['p_lang'])} / {pct(c['m_lang'], c['g_lang'])} |",
              f"| End to end | **Profiles usable without correction** (target >= 0.70) | **{pct(c['usable'], len(files))}** ({c['usable']}/{len(files)}; a CV the pipeline rejects is not usable) |",
              f"| Latency | Seconds per CV: median / p95 / max (target p95 < 15 s), {min(pages, default=0)}-{max(pages, default=0)} pages | "
              f"{quantile(seconds, 0.5):.1f} / {quantile(seconds, 0.95):.1f} / {max(seconds, default=0):.1f} |",
              "", f"Scored in {time.time() - t0:.0f}s. Per-CV mistakes: data/incoming/labels/{args.group}_errors.md (gitignored).", ""]
    (ROOT / "reports" / f"final_{args.group}.md").write_text("\n".join(lines), encoding="utf-8")
    (LABELS / f"{args.group}_errors.md").write_text("\n".join(errors) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
