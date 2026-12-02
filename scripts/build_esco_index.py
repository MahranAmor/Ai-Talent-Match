"""Embed every ESCO label once for stage 4 (cached in data/models/esco_index_<model>/).

On a CPU this takes tens of minutes for about 110,000 skill labels; it only runs again if the ESCO
file or the model changes.
Usage: python scripts/build_esco_index.py [--occupations] [--model NAME]
"""
import argparse
import time
from pathlib import Path

from profileur.link_esco import DEFAULT_MODEL, EscoLinker

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--occupations", action="store_true", help="index ESCO occupations instead of skills")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    args = ap.parse_args()
    t0 = time.time()
    name = "esco_occupations.jsonl" if args.occupations else "esco_skills.jsonl"
    linker = EscoLinker(ROOT / "data" / "esco" / name, ROOT / "data" / "models", args.model)
    print(f"{len(linker.concepts)} concepts, {len(linker.forms)} labels to embed with {args.model}")
    linker.build_index()
    print(f"saved {linker.cache.relative_to(ROOT)} {linker.embeddings.shape} in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
