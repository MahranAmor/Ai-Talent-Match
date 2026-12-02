"""Export the stage 3 level 3 training data for a Kaggle GPU run (synthetic CVs only).

The same data as scripts/train_ner.py, cut into the same windows, as plain text with character
spans (no PDF, no code needed on Kaggle):
- base.jsonl: synthetic T00 train + varied T01-T04 train (x3), as train_ner.py builds it;
- dev.jsonl: synthetic dev + T05, T06 (to pick the best epoch);
- aug_s{seed}.jsonl and augneg_s{seed}.jsonl: ner_augment rewrites of the training profiles
  (variants=2, as the earlier --augment 2 run), without and with the invented project/event lines.
Real CVs never pass here. Writes data/kaggle/ner/ (gitignored).
"""
import json

from autolabel import DATA
from build_skills import training_profiles
from ner_augment import augmented
from ner_data import examples
from profileur.ner import windows
from train_ner import VARIED_REPEAT

OUT = DATA / "kaggle" / "ner"
SEEDS = (42, 43, 44)


def write(name: str, items) -> int:
    n = 0
    with (OUT / name).open("w", encoding="utf-8") as f:
        for doc, spans in items:
            for a, b in windows(doc):
                local = [(s - a, e - a, t) for s, e, t in spans if s >= a and e <= b]
                f.write(json.dumps({"text": doc.text[a:b], "spans": local}, ensure_ascii=False) + "\n")
                n += 1
    return n


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    base, dev = [], []
    for source, repeat in (("synthetic", 1), ("varied", VARIED_REPEAT)):
        base += [(doc, spans) for _, doc, spans in examples(source, ["train"])] * repeat
        dev += [(doc, spans) for _, doc, spans in examples(source, ["dev"])]
    print("base", len(base), "CVs ->", write("base.jsonl", base), "windows")
    print("dev", len(dev), "CVs ->", write("dev.jsonl", dev), "windows")
    profiles = list(training_profiles())
    for seed in SEEDS:
        for neg in (False, True):
            name = f"{'augneg' if neg else 'aug'}_s{seed}.jsonl"
            print(name, write(name, augmented(profiles, variants=2, seed=seed, negatives=neg)), "windows")


if __name__ == "__main__":
    main()
