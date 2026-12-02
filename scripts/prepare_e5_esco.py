"""Prepare the Kaggle fine-tuning of the stage 4 encoder (multilingual-e5-base) on ESCO alone.

Training pairs come only from ESCO's public taxonomy, never from an evaluation set (TechWolf
mentions, the CV set and the job titles stay unseen):
- two names of the same concept (preferred or alternative, English or French): query -> passage;
- the first sentence of a concept's description -> one of its names (phrases, like job-ad mentions).
Skills and occupations both. Also writes the exact label lists the linker indexes, so Kaggle can
encode them in the same order (profileur.link_esco caches the index under a hash of that list).
Writes data/kaggle/esco_ft/ (gitignored): pairs.jsonl, forms_skills.json, forms_occupations.json.
"""
import json
import random
import re

from autolabel import DATA
from profileur.entities import _key
from profileur.link_esco import DEFAULT_MODEL, EscoLinker

OUT = DATA / "kaggle" / "esco_ft"
PAIRS_PER_CONCEPT = 3


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(13)
    pairs = []
    for kind in ("skills", "occupations"):
        path = DATA / "esco" / f"esco_{kind}.jsonl"
        rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
        linker = EscoLinker(path, DATA / "models", DEFAULT_MODEL)
        (OUT / f"forms_{kind}.json").write_text(json.dumps(linker.forms, ensure_ascii=False), encoding="utf-8")
        names = {}
        for form, owner in zip(linker.forms, linker.owner):
            names.setdefault(int(owner), []).append(form)
        for j, forms in names.items():
            distinct = list({_key(f): f for f in forms}.values())
            if len(distinct) >= 2:
                for _ in range(min(PAIRS_PER_CONCEPT, len(distinct) * (len(distinct) - 1))):
                    a, b = rng.sample(distinct, 2)
                    pairs.append({"query": a, "passage": b, "concept": f"{kind}:{j}"})
            desc = rows[j].get("desc_en")
            if desc:
                sentence = re.split(r"(?<=[.])\s", desc, maxsplit=1)[0][:300]
                pairs.append({"query": sentence, "passage": rng.choice(distinct), "concept": f"{kind}:{j}"})
        print(kind, len(linker.forms), "forms,", len(names), "concepts")
    rng.shuffle(pairs)
    with (OUT / "pairs.jsonl").open("w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(len(pairs), "pairs")


if __name__ == "__main__":
    main()
