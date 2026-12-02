"""Build the stage 3 skill dictionary: ESCO labels + technology terms from the training CVs.

Technology terms come from training profiles only (T00 train, templates T01-T04): skills lists,
"Stack" lines and skills marked in bold in bullets. Dev and test profiles are never read here, so
dev measures how the dictionary carries over to unseen CVs.
Writes data/models/skills.json.
"""
import re
from collections import Counter
from pathlib import Path

from autolabel import DATA, ROOT, load
from profileur.entities import SkillDictionary, _key

OUT = DATA / "models" / "skills.json"
ESCO = DATA / "esco" / "esco_skills.jsonl"
BOLD = re.compile(r"\*\*(.+?)\*\*")


def profile_skills(p: dict, lang: str, bold: bool = True) -> list[str]:
    """Every skill the profile writes: skills lists, Stack lines and (if bold) bold terms in bullets."""
    out = [i for g in p["skills"] for i in g["items"][lang]]
    for x in p["experience"] + p["projects"]:
        out += x.get("stack") or []
        if bold:
            for b in x["bullets"]:
                out += BOLD.findall(b[lang])
    parts = []
    for s in out:
        parts.append(s)
        if "/" in s and " " not in s:  # "LoRA/PEFT" is also two skills
            parts += s.split("/")
    return [s.strip() for s in parts if s.strip()]


def training_profiles():
    split = load(ROOT / "splits" / "synthetic.json")
    for pid in split["train"]:
        yield load(DATA / "data" / "profiles" / f"{pid}.json")
    varied = load(ROOT / "splits" / "varied.json")
    for pid in varied["train"]:
        yield load(DATA / "varied" / "data" / "profiles_varied" / f"{pid}.json")


def training_texts():
    """Folded text of every training CV, to see how often a word is used as an ordinary word."""
    from autolabel import cases
    from profileur.extract import extract
    for source in ("synthetic", "varied"):
        for *_, pdf, pid, lang, headings in [(None, *c[1:]) for c in cases(source, ["train"])]:
            yield " ".join(_key(extract(pdf).text).split())


def main() -> None:
    d = SkillDictionary()
    as_skill = Counter()
    for p in training_profiles():
        for lang in ("fr", "en"):
            as_skill.update({_key(t) for t in profile_skills(p, lang)})  # once per CV
    # How many training CVs use each single lowercase term at all, skill or not
    singles = {_key(t) for t in as_skill if len(t.split()) == 1}
    in_text = Counter()
    for text in training_texts():
        words = set(re.findall(r"[\w+#.-]+", text))
        in_text.update(singles & words)
    kept, dropped = [], []
    originals = {}
    for p in training_profiles():
        for lang in ("fr", "en"):
            for t in profile_skills(p, lang):
                originals.setdefault(_key(t), t)
    for key, term in originals.items():
        # A single lowercase word kept only if, in the CVs that use it, it is a listed skill at least
        # half the time: "pricing" in actuarial skill lists stays, "optimisation" in sentences goes
        if len(term.split()) == 1 and term.islower() and as_skill[key] < 0.5 * max(in_text[key], 1):
            dropped.append(term)
            continue
        kept.append(term)
        d.add(term, "tech")
    print(f"single lowercase words dropped as everyday words: {len(dropped)}, e.g. {sorted(dropped)[:15]}")
    n_tech = len(d.entries)
    n_esco = d.add_esco(ESCO) if ESCO.exists() else 0
    d.save(OUT)
    both = sum(1 for e in d.entries.values() if len(e["sources"]) == 2)
    print(f"technology terms from training CVs: {n_tech} | ESCO labels added: {n_esco} | "
          f"dictionary entries: {len(d.entries)} ({both} in both)")
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
