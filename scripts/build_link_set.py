"""Build the annotation sheet for the stage 4 CV set (spec 6.6: 150 hand-annotated mentions).

Mentions come from development data only:
- every distinct skill the pipeline finds (levels 2 and 3) in the real dev CVs, with its line as context;
- topped up with skills written in synthetic dev profiles (T00 dev, varied T05-T06), half French.
The real test CVs and the synthetic test profiles are never read.

For each mention the sheet lists candidate concepts to choose from, in alphabetical order and without
scores or ranks, so the annotator does not see which one the system prefers: the owners of an exact
label, the 10 best dense candidates, and up to 5 concepts with a label containing every word of the
mention. The annotator may also name any other ESCO concept, or decide "not in ESCO".
Writes data/esco/eval/cv_link_pool.json and cv_link_sheet.md (gitignored: they quote CV lines).
"""
import json
import random
import re
from pathlib import Path

from autolabel import DATA, ROOT, load, real_files
from build_skills import profile_skills
from profileur.entities import EntityType, SkillDictionary, _key, extract_entities
from profileur.extract import extract
from profileur.language import guess_language
from profileur.link_esco import DEFAULT_MODEL, EscoLinker
from profileur.ner import NerModel
from profileur.segment import CrfSegmenter

OUT = DATA / "esco" / "eval"
TARGET = 150


def real_mentions():
    crf = CrfSegmenter.load(DATA / "models" / "stage2_crf.pkl")
    skills = SkillDictionary.load(DATA / "models" / "skills.json")
    ner = NerModel(DATA / "models" / "ner_mdeberta")
    out = {}
    for pdf in real_files("dev"):
        doc = extract(pdf)
        lang = guess_language(doc.text)
        for e in extract_entities(doc, crf.predict(doc), skills, ner).entities:
            if e.type is not EntityType.SKILL:
                continue
            text = " ".join(e.text.split())
            line = next((l.text for l in doc.lines if l.start <= e.start < l.end), "")
            out.setdefault((_key(text), lang), {"mention": text, "lang": lang, "source": f"real dev {pdf.name}",
                                                "level": e.level, "context": line})
    return list(out.values())


def synthetic_mentions(seen):
    profiles = [DATA / "data" / "profiles" / f"{pid}.json" for pid in load(ROOT / "splits" / "synthetic.json")["dev"]]
    profiles += [DATA / "varied" / "data" / "profiles_varied" / f"{pid}.json" for pid in load(ROOT / "splits" / "varied.json")["dev"]]
    out = {}
    for path in profiles:
        p = load(path)
        for lang in ("fr", "en"):
            for s in profile_skills(p, lang):
                s = " ".join(s.split())
                key = (_key(s), lang)
                if key not in seen and _key(s) not in {k for k, _ in seen}:
                    out.setdefault(key, {"mention": s, "lang": lang, "source": f"synthetic dev {path.stem}",
                                         "level": None, "context": ""})
    return list(out.values())


def lexical(linker, mention, limit=5):
    words = [w for w in re.findall(r"\w+", _key(mention)) if len(w) > 2]
    if not words:
        return []
    hits = []
    for form, owner in zip(linker.forms, linker.owner):
        k = _key(form)
        if all(re.search(rf"\b{re.escape(w)}\b", k) for w in words):
            if int(owner) not in hits:
                hits.append(int(owner))
                if len(hits) == limit:
                    break
    return hits


def main() -> None:
    real = list({_key(m["mention"]): m for m in reversed(real_mentions())}.values())[::-1]  # one per term
    rng = random.Random(0)
    if len(real) > TARGET:  # more than needed: a fixed random draw, so no choice of easy cases
        real = sorted(rng.sample(real, TARGET), key=lambda m: (m["source"], m["mention"].lower()))
    synth = synthetic_mentions({(_key(m["mention"]), m["lang"]) for m in real})
    rng.shuffle(synth)
    need = max(0, TARGET - len(real))
    fr = [m for m in synth if m["lang"] == "fr"]
    en = [m for m in synth if m["lang"] == "en"]
    picked, keys = [], set()
    for m in [x for pair in zip(fr, en) for x in pair] + fr + en:  # alternate languages
        if len(picked) == need:
            break
        if _key(m["mention"]) not in keys:
            keys.add(_key(m["mention"]))
            picked.append(m)
    mentions = real + picked

    linker = EscoLinker(DATA / "esco" / "esco_skills.jsonl", DATA / "models", DEFAULT_MODEL)
    dense = [[j for j, _ in c] for c in linker.candidates([m["mention"] for m in mentions], k=10)]
    lines = ["# Stage 4 CV set: annotation sheet", "",
             "Guideline: docs/annotation-stage4.md. Candidates are in alphabetical order, without scores.", ""]
    for n, m in enumerate(mentions, 1):
        m["id"] = f"M{n:03d}"
        exact = [c for c, _ in linker.owners.get(_key(m["mention"]), [])]
        pool = sorted(set(exact + dense[n - 1] + lexical(linker, m["mention"])), key=lambda j: linker.concepts[j][1].lower())
        m["candidates"] = [linker.concepts[j][0] for j in pool]
        lines.append(f"## {m['id']} `{m['mention']}` ({m['lang']}, {m['source']})")
        if m["context"]:
            lines.append(f"> {m['context']}")
        lines += [f"- {linker.concepts[j][1]} | {linker.concepts[j][0].rsplit('/', 1)[-1]}" for j in pool] + [""]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "cv_link_pool.json").write_text(json.dumps(mentions, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "cv_link_sheet.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(real)} real dev mentions + {len(picked)} synthetic dev = {len(mentions)}; "
          f"fr {sum(m['lang'] == 'fr' for m in mentions)}, en {sum(m['lang'] == 'en' for m in mentions)}")


if __name__ == "__main__":
    main()
