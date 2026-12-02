"""Training data for stage 3 level 3: entity spans in the synthetic CVs, found from their JSON.

For each CV, every value the generator wrote (skills, job titles, companies, schools, degrees) is
looked up in the stage 1 text, case and accents ignored, whole words only. Overlaps keep the longer
span. The text is then cut into windows of whole lines, small enough for the model.

Run alone to check how many JSON values are found in the text:  python scripts/ner_data.py
"""
import re
from collections import Counter
from pathlib import Path

from autolabel import DATA, cases, load
from build_skills import profile_skills
from profileur.entities import _fold
from profileur.extract import Status, extract, normalize_text
from profileur.ner import windows  # the same windows at training and prediction time

from profileur.ner import TYPES, WINDOW_WORDS  # noqa: E402


def targets(p: dict, lang: str) -> list[tuple[str, str]]:
    out = [(s, "SKILL") for s in profile_skills(p, lang)]
    for x in p["experience"]:
        out += [(x["role"][lang], "JOB_TITLE"), (x["company"], "ORGANIZATION")]
    for x in p["education"]:
        out += [(x["institution"][lang], "SCHOOL"), (x["degree"][lang], "DEGREE")]
    return [(normalize_text(t.replace("**", "")), typ) for t, typ in out if t and t.strip()]


def find_spans(text: str, items: list[tuple[str, str]]) -> tuple[list[tuple[int, int, str]], int, int]:
    """Every whole-word occurrence of each item; returns spans, items found, items looked for."""
    folded = _fold(text).replace("\n", " ")
    candidates, found, wanted = [], 0, 0
    for value, typ in dict.fromkeys(items):  # unique, order kept
        key = _fold(value)
        if not key.strip():
            continue
        wanted += 1
        hits = [m.start() for m in re.finditer(re.escape(key), folded)
                if (m.start() == 0 or not folded[m.start() - 1].isalnum())
                and (m.end() == len(folded) or not folded[m.end()].isalnum())]
        found += bool(hits)
        candidates += [(s, s + len(key), typ) for s in hits]
    candidates.sort(key=lambda c: (-(c[1] - c[0]), c[0]))  # longer spans first
    taken = [False] * len(text)
    spans = []
    for s, e, typ in candidates:
        if not any(taken[s:e]):
            spans.append((s, e, typ))
            for k in range(s, e):
                taken[k] = True
    return sorted(spans), found, wanted


def examples(source: str, groups: list[str]):
    """Yield (group, doc, spans) for the synthetic CVs of the given split groups."""
    base = DATA / "data" / "profiles" if source == "synthetic" else DATA / "varied" / "data" / "profiles_varied"
    for group, pdf, pid, lang, _ in cases(source, groups):
        doc = extract(pdf)
        if doc.status is not Status.OK:
            continue
        spans, _, _ = find_spans(doc.text, targets(load(base / f"{pid}.json"), lang))
        yield group, doc, spans


def main() -> None:
    found_by, wanted_by, spans_by = Counter(), Counter(), Counter()
    n_docs = n_windows = 0
    for source in ("synthetic", "varied"):
        base = DATA / "data" / "profiles" if source == "synthetic" else DATA / "varied" / "data" / "profiles_varied"
        for group, pdf, pid, lang, _ in cases(source, ["train", "dev"]):
            doc = extract(pdf)
            if doc.status is not Status.OK:
                continue
            items = targets(load(base / f"{pid}.json"), lang)
            spans, _, _ = find_spans(doc.text, items)
            n_docs += 1
            n_windows += len(windows(doc))
            for typ in TYPES:
                sub = [i for i in items if i[1] == typ]
                _, f, w = find_spans(doc.text, sub)
                found_by[typ] += f
                wanted_by[typ] += w
            spans_by.update(t for *_, t in spans)
    print(f"{n_docs} CVs, {n_windows} windows of about {WINDOW_WORDS} words")
    for typ in TYPES:
        print(f"  {typ:<13} JSON values found in the text: {found_by[typ]}/{wanted_by[typ]} "
              f"({found_by[typ] / max(wanted_by[typ], 1):.1%}) | labelled spans: {spans_by[typ]}")


if __name__ == "__main__":
    main()
