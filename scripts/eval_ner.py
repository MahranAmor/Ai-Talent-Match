"""Evaluate stage 3 level 3 (the fine-tuned model) on development data.

Per type: strict (exact boundaries) and partial (any overlap) precision, recall and F1, on the dev
groups (T00 dev profiles, T05, T06) against the automatic spans. For skills, also the recall of
skills outside the level 2 dictionary, which only level 3 can find, and the recall of levels 2 and
3 together. Real dev CVs have no span answers: their entities are listed for a check by eye.
Writes reports/stage3_level3.md.
"""
import bisect
import time
from collections import defaultdict
from pathlib import Path

from autolabel import DATA, real_files
from ner_data import examples
from profileur.entities import EntityType, SkillDictionary, _key
from profileur.extract import extract
from profileur.ner import ALLOWED_SECTIONS, TYPES, NerModel, header_name_filter, name_filter, section_filter, skill_filter
from profileur.segment import CrfSegmenter

ROOT = Path(__file__).resolve().parents[1]
MODEL = DATA / "models" / "ner_mdeberta"
REPORT = ROOT / "reports" / "stage3_level3.md"


def prf(tp_p, n_pred, tp_g, n_gold):
    p = tp_p / n_pred if n_pred else 0.0
    r = tp_g / n_gold if n_gold else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def main() -> None:
    t0 = time.time()
    ner = NerModel(MODEL)
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    crf = CrfSegmenter.load(DATA / "models" / "stage2_crf.pkl")
    stats = defaultdict(lambda: defaultdict(int))
    oov = defaultdict(lambda: defaultdict(int))
    for source in ("synthetic", "varied"):
        for group, doc, gold in examples(source, ["dev"]):
            group = "T00 dev" if source == "synthetic" else group
            labels = crf.predict(doc)
            raw = ner.predict(doc)
            pred = [(e.start, e.end, e.type.value) for e in raw]
            filtered = [(e.start, e.end, e.type.value) for e in section_filter(raw, doc, labels)]
            starts = [l.start for l in doc.lines]
            in_allowed = lambda x, labels=labels, starts=starts: (
                x[2] not in ALLOWED_SECTIONS or labels[max(0, bisect.bisect_right(starts, x[0]) - 1)] in ALLOWED_SECTIONS[x[2]])
            level2 = [(e.start, e.end) for e in skills.find(doc, labels)]
            cleaned = [(e.start, e.end) for e in header_name_filter(name_filter(skill_filter(raw, doc), doc), doc, labels)
                       if e.type is EntityType.SKILL]
            g_sk = {(a, b) for a, b, t in gold if t == "SKILL"}
            sf = stats[(group, "skill_filter")]
            sf["gold"] += len(g_sk)
            sf["pred"] += sum(t == "SKILL" for *_, t in pred)
            sf["strict"] += len(g_sk & {(a, b) for a, b, t in pred if t == "SKILL"})
            sf["c_pred"] += len(cleaned)
            sf["c_strict"] += len(g_sk & set(cleaned))
            for typ in TYPES:
                g = [s for s in gold if s[2] == typ]
                p = [s for s in pred if s[2] == typ]
                st = stats[(group, typ)]
                st["gold"] += len(g)
                st["pred"] += len(p)
                st["strict"] += len(set(g) & set(p))
                st["partial_p"] += sum(any(a < d and c < b for c, d, _ in g) for a, b, _ in p)
                st["partial_g"] += sum(any(a < d and c < b for c, d, _ in p) for a, b, _ in g)
                pf = [x for x in filtered if x[2] == typ]
                st["f_pred"] += len(pf)
                st["f_strict"] += len(set(g) & set(pf))
                # The same rule on the answers: a job title of an experience entry, not a headline mention
                gf = [x for x in g if in_allowed(x)]
                st["e_gold"] += len(gf)
                st["e_strict"] += len(set(gf) & set(pf))
            for a, b, typ in gold:
                if typ != "SKILL":
                    continue
                o = oov[group]
                by_model = any(c < b and a < d for c, d, t in pred if t == "SKILL")
                by_dict = any(c < b and a < d for c, d in level2)
                o["gold"] += 1
                o["level2"] += by_dict
                o["both"] += by_dict or by_model
                if _key(doc.text[a:b]) not in skills.entries:
                    o["oov"] += 1
                    o["oov_found"] += by_model

    groups = sorted({g for g, t in stats if t != "skill_filter"})
    lines = ["# Stage 3, level 3: fine-tuned mDeBERTa-v3", "",
             "Development data only, against the automatic spans from the JSON profiles. T05 and T06 are",
             "styles never seen in training. Strict = exact boundaries, partial = any overlap with the same type.", "",
             "| Type | " + " | ".join(f"{g}: strict P / R / F1" for g in groups) + " | " +
             " | ".join(f"{g}: partial F1" for g in groups) + " |",
             "|---|" + "---|" * (2 * len(groups))]
    for typ in TYPES:
        cells, partial = [], []
        for g in groups:
            st = stats[(g, typ)]
            p, r, f = prf(st["strict"], st["pred"], st["strict"], st["gold"])
            cells.append(f"{p:.3f} / {r:.3f} / {f:.3f}")
            partial.append(f"{prf(st['partial_p'], st['pred'], st['partial_g'], st['gold'])[2]:.3f}")
        lines.append(f"| {typ} | " + " | ".join(cells) + " | " + " | ".join(partial) + " |")
    lines += ["", "## With the section rule (stage 2): strict F1", "",
              "The rule: a job title must be in an experience-type section, a school or degree in EDUCATION.",
              "Cells: no rule / rule, scored against every mention / rule, scored against entry mentions only",
              "(the answers filtered by the same rule: a headline \"Data Engineer\" is not an experience's title).", "",
              "| Type | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    for typ in TYPES:
        cells = []
        for g in groups:
            st = stats[(g, typ)]
            before = prf(st["strict"], st["pred"], st["strict"], st["gold"])[2]
            after = prf(st["f_strict"], st["f_pred"], st["f_strict"], st["gold"])[2]
            entry = prf(st["e_strict"], st["f_pred"], st["e_strict"], st["e_gold"])[2]
            cells.append(f"{before:.3f} / {after:.3f} / {entry:.3f}")
        lines.append(f"| {typ} | " + " | ".join(cells) + " |")
    lines += ["", "## Skills: what level 3 adds to the dictionary", "",
              "| Group | Gold skill spans | Found by level 2 | Found by level 2 or 3 | Outside the dictionary | "
              "of which found by level 3 |", "|---|---|---|---|---|---|"]
    for g in groups:
        o = oov[g]
        lines.append(f"| {g} | {o['gold']} | {o['level2'] / o['gold']:.3f} | {o['both'] / o['gold']:.3f} | "
                     f"{o['oov']} | {o['oov_found'] / max(o['oov'], 1):.3f} |")

    lines += ["", "## Skill filters (profileur.ner.skill_filter + name_filter + header_name_filter): strict SKILL P / R / F1, "
                  "before -> after", "",
              "| Group | Before | After |", "|---|---|---|"]
    for g in groups:
        sf = stats[(g, "skill_filter")]
        b = prf(sf["strict"], sf["pred"], sf["strict"], sf["gold"])
        a = prf(sf["c_strict"], sf["c_pred"], sf["c_strict"], sf["gold"])
        lines.append(f"| {g} | {' / '.join(f'{x:.3f}' for x in b)} | {' / '.join(f'{x:.3f}' for x in a)} |")
    lines += ["", "Real dev CVs, every level 3 skill the filter drops or extends (check by eye):", ""]
    for pdf in real_files("dev"):
        doc = extract(pdf)
        raw = [e for e in ner.predict(doc) if e.type is EntityType.SKILL]
        after = {e.end: e for e in header_name_filter(name_filter(skill_filter(raw, doc), doc), doc, crf.predict(doc))}
        dropped = [e.text for e in raw if e.end not in after]
        extended = [f"{e.text} -> {after[e.end].text}" for e in raw if e.end in after and after[e.end].start != e.start]
        lines.append(f"- **{pdf.name}**: dropped {len(dropped)}: " + "; ".join(t.replace(chr(10), ' ') for t in dropped))
        lines.append(f"  - extended {len(extended)}: " + "; ".join(t.replace(chr(10), ' ') for t in extended))

    lines += ["", "## Real dev CVs (no span answers: check by eye)", ""]
    for pdf in real_files("dev"):
        doc = extract(pdf)
        ents = section_filter(ner.predict(doc), doc, crf.predict(doc))
        lines.append(f"- **{pdf.name}** (after the section rule)")
        for typ in ("JOB_TITLE", "ORGANIZATION", "SCHOOL", "DEGREE"):
            found = [e.text.replace("\n", " ") for e in ents if e.type.value == typ]
            lines.append(f"  - {typ}: " + ("; ".join(found) if found else "-"))
        known = {_key(e.text) for e in skills.find(doc, crf.predict(doc))}
        new = sorted({e.text.replace("\n", " ") for e in ents if e.type is EntityType.SKILL and _key(e.text) not in known})
        lines.append(f"  - SKILL found only by level 3: " + (", ".join(new) if new else "-"))
    lines += ["", f"Evaluated in {time.time() - t0:.0f}s.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
