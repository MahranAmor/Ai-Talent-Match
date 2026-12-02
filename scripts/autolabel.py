"""Automatic stage 2 labels for the synthetic CVs, from their JSON profiles.

The generator knows which section titles it wrote and in which order, so every line can be
labelled without hand annotation: the title line is SECTION_HEADER, the lines below it take the
title's section, and everything above the first title is CONTACT. A title that cannot be found
stops the labelling of that CV, which is then reported instead of being labelled wrongly.

Run it alone to check the labels:  python scripts/autolabel.py
"""
import csv
from collections import Counter
from pathlib import Path

from eval_stage1 import DATA, ROOT, SYNTHETIC_TITLES, load, present_sections, varied_label
from profileur.extract import Status, extract
from profileur.segment import Label, _fill

SECTION_LABEL = {
    "summary": Label.SUMMARY, "experience": Label.EXPERIENCE, "education": Label.EDUCATION,
    "projects": Label.PROJECT, "skills": Label.SKILLS, "languages": Label.LANGUAGE,
    "certifications": Label.OTHER, "awards": Label.OTHER, "publications": Label.OTHER,
    "volunteering": Label.OTHER, "contact": Label.CONTACT,
}


class LabelError(Exception):
    pass


def gold_labels(doc, headings: list[tuple[str, str]], sections: bool = True) -> list[str]:
    """headings: (section, title as written) in reading order. With sections=False the first item
    is already a Label value ("SKILLS"), as in the real dev answers."""
    lines = [l.text for l in doc.lines]
    headers = [None] * len(lines)
    start = 1
    for section, title in headings:
        i = next((k for k in range(start, len(lines)) if lines[k] == title), None)
        if i is None:
            raise LabelError(f"heading {title!r} not found after line {start}")
        headers[i] = SECTION_LABEL[section] if sections else Label(section)
        start = i + 1
    return _fill(headers, len(lines))


def cases(source: str, groups: list[str]):
    """Yield (group name, pdf path, profile id, lang, headings) for one source and split groups."""
    if source == "synthetic":
        split = load(ROOT / "splits" / "synthetic.json")
        manifest = {r["id"]: r for r in csv.DictReader((DATA / "output" / "manifest.csv").open(encoding="utf-8"))}
        for group in groups:
            for pid in split[group]:
                p = load(DATA / "data" / "profiles" / f"{pid}.json")
                for lang in ("fr", "en"):
                    headings = [(s, SYNTHETIC_TITLES[lang][s]) for s in present_sections(p)]
                    yield f"T00 {group}", DATA / manifest[pid][f"{lang}_path"], pid, lang, headings
    else:
        base = DATA / "varied"
        split = load(ROOT / "splits" / "varied.json")
        manifest = {r["id"]: r for r in csv.DictReader((base / "output_varied" / "manifest.csv").open(encoding="utf-8"))}
        for group in groups:
            for pid in split[group]:
                p = load(base / "data" / "profiles_varied" / f"{pid}.json")
                tpl = manifest[pid]["template"]
                for lang in ("fr", "en"):
                    headings = [(s, varied_label(tpl, s, lang)) for s in present_sections(p)]
                    yield tpl, base / manifest[pid][f"{lang}_path"], pid, lang, headings


def labelled(source: str, groups: list[str]):
    """Yield (group, doc, gold labels, headings) and skip, with a message, CVs that cannot be labelled.

    headings: (title text, Label) of the CV, used to learn the heading dictionary from training CVs.
    """
    for group, pdf, pid, lang, headings in cases(source, groups):
        doc = extract(pdf)
        if doc.status is not Status.OK:
            print(f"skipped {pdf.name}: status {doc.status.value}")
            continue
        try:
            labels = gold_labels(doc, headings)
        except LabelError as e:
            print(f"skipped {pdf.name}: {e}")
            continue
        yield group, doc, labels, [(title, SECTION_LABEL[s]) for s, title in headings]


REAL_HEADINGS = DATA / "incoming" / "labels" / "headings.json"


def real_files(group: str = "dev") -> list[Path]:
    """Real CV files of one split group ("dev" or "test"), by person (splits/real.json).

    Development scripts must only ever ask for "dev": the test CVs are opened once, at the end.
    """
    people = set(load(ROOT / "splits" / "real.json")[group])
    rows = csv.DictReader((DATA / "incoming" / "sources.csv").open(encoding="utf-8"))
    return [DATA / "incoming" / r["file"] for r in rows if r["person"] in people]


def real_labelled():
    """Yield ("real dev", doc, gold labels, headings) for real CVs with hand-decided headings.

    Headings are stored by their text, in reading order, and found the same way as for the
    synthetic CVs: a heading that cannot be found stops the labelling instead of shifting it.
    """
    if not REAL_HEADINGS.exists():
        return
    gold = load(REAL_HEADINGS)
    for name, heads in gold["cvs"].items():
        doc = extract(DATA / "incoming" / name)
        labels = gold_labels(doc, [(label, text) for text, label in heads], sections=False)
        yield "real dev", doc, labels, [(text, Label(label)) for text, label in heads]


def main() -> None:
    counts, docs = Counter(), Counter()
    for source, groups in (("synthetic", ["train", "dev"]), ("varied", ["train", "dev"])):
        for group, doc, labels, _ in labelled(source, groups):
            docs[group] += 1
            counts.update(labels)
    print("labelled CVs per group:", dict(docs))
    total = sum(counts.values())
    for lab in Label:
        print(f"  {lab.value:<15} {counts[lab.value]:>6} lines ({counts[lab.value] / total:.1%})")


if __name__ == "__main__":
    main()
