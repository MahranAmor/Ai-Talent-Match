"""Evaluate stage 3 level 1 (contacts, dates, name) on development data.

Synthetic CVs (train + dev profiles and templates) are scored against their JSON profiles; real dev
CVs against data/incoming/labels/contacts.json (hand-written, ignored by git). Test sets stay closed.
The name uses the stage 2 labels from the saved CRF, as in the real pipeline.
"""
import re
from collections import Counter, defaultdict
from pathlib import Path

from autolabel import DATA, ROOT, cases, load
from build_skills import profile_skills
from profileur.entities import EntityType, SkillDictionary, _key, extract_entities
from profileur.extract import Status, extract
from profileur.segment import CrfSegmenter

REPORT = ROOT / "reports" / "stage3.md"
REAL_GOLD = DATA / "incoming" / "labels" / "contacts.json"
FIELDS = ("name", "email", "phone", "linkedin", "github")


def digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def found_fields(ents) -> dict:
    first = lambda t: next((e for e in ents.entities if e.type is t), None)
    name, email, phone = first(EntityType.NAME), first(EntityType.EMAIL), first(EntityType.PHONE)
    linkedin, github = first(EntityType.LINKEDIN), first(EntityType.GITHUB)
    return {
        "name": name.value["name"] if name else None,
        "email": email.value["email"] if email else None,
        "phone": phone.value["e164"] if phone else None,
        "linkedin": linkedin.value["url"] if linkedin else None,
        "github": github.value["url"] if github else None,
    }


def field_ok(field: str, got, gold) -> bool:
    if gold is None:
        return got is None
    if got is None:
        return False
    if field == "phone":
        return digits(got).endswith(digits(gold)[-8:])
    if field in ("linkedin", "github"):
        return got.lower().split("//")[-1].rstrip("/") == gold.lower().split("//")[-1].rstrip("/")
    return got.lower() == gold.lower()


def gold_dates(p: dict) -> list[tuple]:
    """(start, end) per dated entry; end is "present" for ongoing, or equal to start for one date."""
    out = []
    for x in p["experience"] + p["education"] + p["projects"] + p["certifications"]:
        if x.get("start"):
            end = x.get("end") or x["start"]
            out.append((x["start"], end))
    return out


def date_found(ents, start: str, end: str) -> bool:
    for e in ents.entities:
        v = e.value or {}
        if e.type is EntityType.DATE_RANGE:
            if v["start"] == start and ((end == "present" and v["ongoing"]) or v["end"] == end):
                return True
        elif e.type is EntityType.DATE and start == end and v["date"] == start:
            return True
    return False


def spans_valid(doc, ents) -> bool:
    return all(doc.text[e.start:e.end] == e.text for e in ents.entities)


def gold_skill_keys(p: dict, lang: str) -> set[str]:
    """Skills of the profile as dictionary keys; "LoRA/PEFT" counts as its two parts."""
    keys = {_key(s) for s in profile_skills(p, lang)}
    return {k for k in keys if not ("/" in k and " " not in k and all(part in keys for part in k.split("/")))}


def main() -> None:
    crf = CrfSegmenter.load(DATA / "models" / "stage2_crf.pkl")
    skills_path = DATA / "models" / "skills.json"
    skills = SkillDictionary.load(skills_path) if skills_path.exists() else None
    rows = defaultdict(lambda: defaultdict(int))
    skill_rows = defaultdict(lambda: defaultdict(int))
    missed_examples = defaultdict(Counter)
    problems = []

    def run(pdf):
        doc = extract(pdf)
        labels = crf.predict(doc)
        return doc, extract_entities(doc, labels, skills)

    for source in ("synthetic", "varied"):
        for split_group, pdf, pid, lang, _ in cases(source, ["train", "dev"]):
            group = split_group if source == "varied" else "T00"
            is_dev = split_group in ("T00 dev", "T05", "T06")
            base = DATA / "data" / "profiles" if source == "synthetic" else DATA / "varied" / "data" / "profiles_varied"
            p = load(base / f"{pid}.json")
            doc, ents = run(pdf)
            if doc.status is not Status.OK:
                continue
            r = rows[group]
            r["cvs"] += 1
            r["spans"] += spans_valid(doc, ents)
            got = found_fields(ents)
            gold = {"name": p["full_name"], "email": p["email"], "phone": p["phone"],
                    "linkedin": p.get("linkedin"), "github": p.get("github")}
            for f in FIELDS:
                ok = field_ok(f, got[f], gold[f])
                r[f] += ok
                if not ok:
                    problems.append(f"- {group} {pdf.name}: {f} expected {gold[f]!r}, got {got[f]!r}")
            for start, end in gold_dates(p):
                r["dates_total"] += 1
                if date_found(ents, start, end):
                    r["dates_found"] += 1
                else:
                    problems.append(f"- {group} {pdf.name}: date {start} - {end} not found")
            r["date_entities"] += sum(e.type in (EntityType.DATE, EntityType.DATE_RANGE) for e in ents.entities)
            if skills and is_dev:  # training CVs gave the vocabulary: score skills on dev only
                s = skill_rows["T00 dev" if source == "synthetic" else group]
                gold = gold_skill_keys(p, lang)
                pred = {_key(e.text) for e in ents.entities if e.type is EntityType.SKILL}
                s["cvs"] += 1
                s["gold"] += len(gold)
                s["pred"] += len(pred)
                s["hit"] += len(gold & pred)
                s["oov"] += sum(k not in skills.entries for k in gold)
                missed_examples[group if source == "varied" else "T00 dev"].update(gold - pred)

    real_rows = []
    if REAL_GOLD.exists():
        gold_all = load(REAL_GOLD)["cvs"]
        r = rows["real dev"]
        for name, gold in gold_all.items():
            doc, ents = run(DATA / "incoming" / name)
            got = found_fields(ents)
            r["cvs"] += 1
            r["spans"] += spans_valid(doc, ents)
            for f in FIELDS:
                ok = field_ok(f, got[f], gold.get(f))
                r[f] += ok
                if not ok:
                    problems.append(f"- real dev {name}: {f} expected {gold.get(f)!r}, got {got[f]!r}")
            dated = [e.text for e in ents.entities if e.type in (EntityType.DATE, EntityType.DATE_RANGE)]
            r["date_entities"] += len(dated)
            found_skills = [e.text for e in ents.entities if e.type is EntityType.SKILL]
            real_rows.append((name, len(dated), dated, found_skills))

    head = "| Group | CVs | Spans valid | Name | Email | Phone | LinkedIn | GitHub | Entry dates found | Date entities |"
    table = [head, "|" + "---|" * 10]
    for g, r in sorted(rows.items(), key=lambda kv: (kv[0] == "real dev", kv[0])):
        n = r["cvs"]
        dates = f"{r['dates_found']}/{r['dates_total']}" if r["dates_total"] else "see below"
        table.append(f"| {g} | {n} | {r['spans']}/{n} | " + " | ".join(f"{r[f]}/{n}" for f in FIELDS)
                     + f" | {dates} | {r['date_entities']} |")
    report = ["# Stage 3, level 1: contacts, dates and name", "",
              "Development data only. A field counts as correct when it matches the answer, or when both are",
              "empty (no LinkedIn written in the CV and none extracted). The name uses stage 2 labels from the saved CRF.",
              "Real dev: LinkedIn and GitHub written only as clickable words (\"LinkedIn\") count as absent from the text.", "",
              *table, ""]
    if skill_rows:
        report += ["## Level 2: skills (dev CVs; the vocabulary comes from training CVs only)", "",
                   "Precision is against the JSON skills, so it is a lower bound: ESCO also finds real skills the",
                   "JSON does not list. Out of vocabulary = dev skills absent from the dictionary, which level 2",
                   "cannot find and level 3 must.", "",
                   "| Group | CVs | Recall | Precision (lower bound) | Out of vocabulary | Missed, examples |",
                   "|---|---|---|---|---|---|"]
        for g, s in sorted(skill_rows.items()):
            rec = s["hit"] / s["gold"] if s["gold"] else 0
            prec = s["hit"] / s["pred"] if s["pred"] else 0
            oov = s["oov"] / s["gold"] if s["gold"] else 0
            missed = ", ".join(k for k, _ in missed_examples[g].most_common(8))
            report.append(f"| {g} | {s['cvs']} | {rec:.3f} | {prec:.3f} | {oov:.1%} | {missed} |")
        report.append("")
    if real_rows:
        report += ["## Real dev CVs (checked by eye; no date or skill answers yet)", ""]
        for n, k, d, sk in real_rows:
            report.append(f"- {n}: {k} dates: " + "; ".join(d))
            if sk:
                report.append(f"  - {len(sk)} skills: " + ", ".join(sk))
        report.append("")
    if problems:
        report += [f"## Problems ({len(problems)})", ""] + problems[:80] + [""]
    REPORT.write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
