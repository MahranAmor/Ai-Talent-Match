"""Evaluate stage 1 against the JSON profiles of the synthetic CVs, and run it on real CVs.

Only development data is scored: train + dev of each split. Test sets stay closed until the
final evaluation. Every extraction is saved to data/runs/<sha256>/stage1.json.

Sets:
  synthetic  200 CVs, one template (data/output)          -> train + dev profiles
  varied     60 CVs, 10 templates (data/varied)            -> train + dev templates, plus the
                                                              two-column templates (must be rejected)
  real       friends' CVs, no JSON (data/incoming)         -> dev people only (splits/real.json):
                                                              status and extraction
"""
import csv
import json
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

from profileur.extract import Status, extract, normalize_text, save_stage

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RUNS = DATA / "runs"
REPORT = ROOT / "reports" / "stage1.md"



def varied_label(style, section, lang):
    """Section wording of each varied template. styles.py lives in data/ (not in git), so it is imported
    only here: the app imports this module through A3 and must start on a clone without data/varied."""
    if str(DATA / "varied" / "scripts") not in sys.path:
        sys.path.insert(0, str(DATA / "varied" / "scripts"))
    from styles import label
    return label(style, section, lang)


SYNTHETIC_TITLES = {
    "en": {"summary": "Summary", "education": "Education", "experience": "Professional Experience",
           "projects": "Projects", "skills": "Technical Skills", "certifications": "Certifications",
           "awards": "Awards", "publications": "Publications", "volunteering": "Volunteering",
           "languages": "Languages"},
    "fr": {"summary": "Profil", "education": "Formation", "experience": "Expérience professionnelle",
           "projects": "Projets", "skills": "Compétences techniques", "certifications": "Certifications",
           "awards": "Distinctions", "publications": "Publications", "volunteering": "Bénévolat",
           "languages": "Langues"},
}
YEAR = re.compile(r"\b(19|20)\d{2}\b")


def clean(s: str) -> str:
    return normalize_text(s.replace("**", ""))


def present_sections(p: dict) -> list[str]:
    return [s for s in p["section_order"] if (p["summary"] if s == "summary" else p.get(s))]


def entry_keys(p: dict, lang: str) -> list[str]:
    """Text that identifies each dated entry: company, institution, project or certificate."""
    keys = [x["company"] for x in p["experience"]]
    keys += [x["institution"][lang] for x in p["education"]]
    keys += [x["title"][lang] for x in p["projects"]]
    keys += [x["text"][lang] for x in p["certifications"]]
    return [clean(k)[:40] for k in keys]


def score(doc, p: dict, lang: str, titles: list[str]) -> dict:
    lines = [l.text for l in doc.lines]
    flat = doc.text.replace("\n", " ")
    r = {"status_ok": doc.status is Status.OK}
    r["spans_valid"] = all(doc.text[l.start:l.end] == l.text for l in doc.lines) and all(
        doc.text[s.start:s.end] in l.text for l in doc.lines for s in l.segments)
    r["name_first"] = bool(lines) and lines[0].lower() == clean(p["full_name"]).lower()
    r["email_phone"] = clean(p["email"]) in flat and clean(p["phone"]) in flat

    found = [lines.index(t) for t in titles if t in lines]
    r["titles"] = (len(found), len(titles))
    r["titles_in_order"] = found == sorted(found)
    # The first template's clue (bigger + rule below): how many titles does it still catch?
    clue = {i for i, l in enumerate(doc.lines) if i > 0 and l.size_ratio >= 1.15 and l.rule_below}
    r["old_clue"] = (len(clue & set(found)), len(found))

    same = near = lost = 0
    for key in entry_keys(p, lang):
        i = next((i for i, l in enumerate(lines) if key in l), None)
        if i is None:
            lost += 1
        elif YEAR.search(lines[i]):
            same += 1
        elif any(YEAR.search(lines[j]) for j in range(max(0, i - 1), min(len(lines), i + 3))):
            near += 1
        else:
            lost += 1
    r["dates"] = (same, near, lost)

    texts = [b[lang] for x in p["experience"] + p["projects"] for b in x["bullets"]]
    texts += [d[lang] for x in p["education"] for d in x["details"]]
    texts += [i for g in p["skills"] for i in g["items"][lang]]
    r["fidelity"] = (sum(clean(t) in flat for t in texts), len(texts))
    return r


def run(pdf: Path):
    t = time.perf_counter()
    doc = extract(pdf)
    elapsed = time.perf_counter() - t
    save_stage(doc, doc.source_sha256, 1, RUNS)
    return doc, elapsed


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def synthetic_cases():
    split = load(ROOT / "splits" / "synthetic.json")
    manifest = {r["id"]: r for r in csv.DictReader((DATA / "output" / "manifest.csv").open(encoding="utf-8"))}
    for pid in split["train"] + split["dev"]:
        p = load(DATA / "data" / "profiles" / f"{pid}.json")
        for lang in ("fr", "en"):
            titles = [SYNTHETIC_TITLES[lang][s] for s in present_sections(p)]
            yield "T00 (original)", DATA / manifest[pid][f"{lang}_path"], p, lang, titles


def varied_cases(groups):
    base = DATA / "varied"
    split = load(ROOT / "splits" / "varied.json")
    manifest = {r["id"]: r for r in csv.DictReader((base / "output_varied" / "manifest.csv").open(encoding="utf-8"))}
    for pid in [i for g in groups for i in split[g]]:
        p = load(base / "data" / "profiles_varied" / f"{pid}.json")
        tpl = manifest[pid]["template"]
        for lang in ("fr", "en"):
            titles = [varied_label(tpl, s, lang) for s in present_sections(p)]
            yield tpl, base / manifest[pid][f"{lang}_path"], p, lang, titles


def fraction(rows, key, i=0):
    return sum(r[key][i] for r in rows), sum(r[key][1] for r in rows) if key != "dates" else None


def table(groups: dict[str, list[dict]]) -> str:
    head = ("| Template | CVs | Status OK | Spans valid | Name first | Email + phone | Titles found | "
            "Titles in order | Old clue catches | Dates on line | Dates nearby | Dates lost | Text found |")
    out = [head, "|" + "---|" * head.count("|")[:-1] if False else "|" + "|".join("---" for _ in range(13)) + "|"]
    for name, rows in groups.items():
        n = len(rows)
        tf, tt = sum(r["titles"][0] for r in rows), sum(r["titles"][1] for r in rows)
        cf, ct = sum(r["old_clue"][0] for r in rows), sum(r["old_clue"][1] for r in rows)
        ds, dn, dl = (sum(r["dates"][k] for r in rows) for k in range(3))
        ff, ft = sum(r["fidelity"][0] for r in rows), sum(r["fidelity"][1] for r in rows)
        out.append(
            f"| {name} | {n} | {sum(r['status_ok'] for r in rows)}/{n} | {sum(r['spans_valid'] for r in rows)}/{n} | "
            f"{sum(r['name_first'] for r in rows)}/{n} | {sum(r['email_phone'] for r in rows)}/{n} | {tf}/{tt} | "
            f"{sum(r['titles_in_order'] for r in rows)}/{n} | {cf}/{ct} | {ds} | {dn} | {dl} | {ff}/{ft} |")
    return "\n".join(out)


def main() -> None:
    times = []
    scored = defaultdict(list)
    problems = []
    for tpl, pdf, p, lang, titles in list(synthetic_cases()) + list(varied_cases(["train", "dev"])):
        doc, elapsed = run(pdf)
        times.append(elapsed)
        r = score(doc, p, lang, titles)
        scored[tpl].append(r)
        if not r["status_ok"] or r["dates"][2] or r["titles"][0] < r["titles"][1] or r["fidelity"][0] < r["fidelity"][1] or not r["name_first"]:
            problems.append(f"- {tpl} {pdf.name}: status {doc.status.value}, name first {r['name_first']}, "
                            f"titles {r['titles']}, dates (on line, nearby, lost) {r['dates']}, text {r['fidelity']}")

    rejected = []
    for tpl, pdf, *_ in varied_cases(["out_of_scope"]):
        doc, elapsed = run(pdf)
        times.append(elapsed)
        rejected.append((tpl, pdf.name, doc.status.value))

    real = []
    from autolabel import real_files  # dev CVs only: the real test CVs stay closed
    for pdf in real_files("dev"):
        doc, elapsed = run(pdf)
        times.append(elapsed)
        real.append((pdf.name, doc.status.value, doc.pages, len(doc.lines), sum(l.bullet for l in doc.lines),
                     sum(1 for l in doc.lines if len(l.segments) > 1), doc.body_size, f"{1000 * elapsed:.0f} ms"))

    report = ["# Stage 1 evaluation", "",
              "Development data only (train + dev). Test profiles and test templates are not opened.", "",
              "## CVs with known answers (JSON)", "", table(dict(sorted(scored.items()))), "",
              "*Old clue* = the rule that was perfect on the first template: bigger than body text and a rule below.", "",
              "## Two-column templates (must be rejected)", "",
              "| Template | CV | Status |", "|---|---|---|"]
    report += [f"| {t} | {n} | {s} |" for t, n, s in rejected]
    report += ["", f"Rejected: {sum(s == Status.TWO_COLUMNS.value for *_, s in rejected)}/{len(rejected)}", "",
               "## Real CVs (no JSON, extraction only)", "",
               "| CV | Status | Pages | Lines | Bullets | Lines with segments | Body size | Time |", "|---|---|---|---|---|---|---|---|"]
    report += ["| " + " | ".join(str(x) for x in row) + " |" for row in real]
    report += ["", f"Time per CV: median {1000 * statistics.median(times):.1f} ms, max {1000 * max(times):.1f} ms", ""]
    if problems:
        report += ["## CVs with a problem", ""] + problems[:60] + [""]
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(report), encoding="utf-8")
    old = ROOT / "reports" / "stage1_synthetic.md"
    if old.exists():
        old.unlink()  # replaced by reports/stage1.md
    print("\n".join(report))


if __name__ == "__main__":
    main()
